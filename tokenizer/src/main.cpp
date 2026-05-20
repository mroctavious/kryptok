#include <curl/curl.h>
#include <nlohmann/json.hpp>
#include <openssl/bio.h>
#include <openssl/buffer.h>
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <openssl/sha.h>

#include <chrono>
#include <cctype>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

using json = nlohmann::json;

struct Config {
    std::string connstr;
    std::string query_url;
    std::string username;
    std::string password;
    std::string bucket;
    std::string scope;
    std::string token_hash_salt;
    std::string key_wrap_secret_b64;
    int poll_interval_ms;
    bool tls_verify;
};

struct GcmResult {
    std::vector<unsigned char> nonce;
    std::vector<unsigned char> tag;
    std::vector<unsigned char> ciphertext;
};

static std::string env_required(const char* name) {
    const char* value = std::getenv(name);
    if (!value || std::string(value).empty()) {
        throw std::runtime_error(std::string("missing env ") + name);
    }
    return value;
}

static std::string env_or(const char* name, const std::string& fallback) {
    const char* value = std::getenv(name);
    if (!value || std::string(value).empty()) return fallback;
    return value;
}

static int64_t now_ms() {
    using namespace std::chrono;
    return duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count();
}

static std::string iso_now() {
    auto now = std::chrono::system_clock::now();
    auto t = std::chrono::system_clock::to_time_t(now);
    std::tm tm{};
    gmtime_r(&t, &tm);
    std::ostringstream out;
    out << std::put_time(&tm, "%FT%TZ");
    return out.str();
}

static std::string query_url_from_connstr(const std::string& connstr) {
    std::string host = connstr;
    const std::string secure = "couchbases://";
    const std::string plain = "couchbase://";
    if (host.rfind(secure, 0) == 0) host = host.substr(secure.size());
    if (host.rfind(plain, 0) == 0) host = host.substr(plain.size());
    auto slash = host.find('/');
    if (slash != std::string::npos) host = host.substr(0, slash);
    return "https://" + host + ":18093/query/service";
}

static std::string hex(const std::vector<unsigned char>& bytes) {
    static const char* digits = "0123456789abcdef";
    std::string out;
    out.reserve(bytes.size() * 2);
    for (unsigned char b : bytes) {
        out.push_back(digits[b >> 4]);
        out.push_back(digits[b & 0x0F]);
    }
    return out;
}

static std::vector<unsigned char> random_bytes(size_t n) {
    std::vector<unsigned char> out(n);
    if (RAND_bytes(out.data(), static_cast<int>(out.size())) != 1) {
        throw std::runtime_error("RAND_bytes failed");
    }
    return out;
}

static std::string sha512_hex(const std::string& input) {
    unsigned char digest[SHA512_DIGEST_LENGTH];
    SHA512(reinterpret_cast<const unsigned char*>(input.data()), input.size(), digest);
    std::vector<unsigned char> bytes(digest, digest + SHA512_DIGEST_LENGTH);
    return hex(bytes);
}

static std::string b64_encode(const std::vector<unsigned char>& input) {
    BIO* bio = BIO_new(BIO_s_mem());
    BIO* b64 = BIO_new(BIO_f_base64());
    BIO_set_flags(b64, BIO_FLAGS_BASE64_NO_NL);
    BIO_push(b64, bio);
    BIO_write(b64, input.data(), static_cast<int>(input.size()));
    BIO_flush(b64);
    BUF_MEM* buffer = nullptr;
    BIO_get_mem_ptr(b64, &buffer);
    std::string out(buffer->data, buffer->length);
    BIO_free_all(b64);
    return out;
}

static std::vector<unsigned char> b64_decode(const std::string& input) {
    std::vector<unsigned char> out(input.size());
    BIO* bio = BIO_new_mem_buf(input.data(), static_cast<int>(input.size()));
    BIO* b64 = BIO_new(BIO_f_base64());
    BIO_set_flags(b64, BIO_FLAGS_BASE64_NO_NL);
    BIO_push(b64, bio);
    int len = BIO_read(b64, out.data(), static_cast<int>(out.size()));
    if (len < 0) len = 0;
    out.resize(static_cast<size_t>(len));
    BIO_free_all(b64);
    return out;
}

static GcmResult aes_gcm_encrypt(const std::vector<unsigned char>& key,
                                 const std::vector<unsigned char>& plaintext,
                                 const std::string& aad) {
    GcmResult result;
    result.nonce = random_bytes(12);
    result.tag.resize(16);
    result.ciphertext.resize(plaintext.size());
    EVP_CIPHER_CTX* ctx = EVP_CIPHER_CTX_new();
    if (!ctx) throw std::runtime_error("EVP_CIPHER_CTX_new failed");
    int len = 0;
    if (EVP_EncryptInit_ex(ctx, EVP_aes_256_gcm(), nullptr, nullptr, nullptr) != 1) throw std::runtime_error("encrypt init failed");
    if (EVP_EncryptInit_ex(ctx, nullptr, nullptr, key.data(), result.nonce.data()) != 1) throw std::runtime_error("encrypt key init failed");
    if (!aad.empty() && EVP_EncryptUpdate(ctx, nullptr, &len, reinterpret_cast<const unsigned char*>(aad.data()), static_cast<int>(aad.size())) != 1) throw std::runtime_error("encrypt aad failed");
    if (!plaintext.empty() && EVP_EncryptUpdate(ctx, result.ciphertext.data(), &len, plaintext.data(), static_cast<int>(plaintext.size())) != 1) throw std::runtime_error("encrypt update failed");
    int total = len;
    if (EVP_EncryptFinal_ex(ctx, result.ciphertext.data() + total, &len) != 1) throw std::runtime_error("encrypt final failed");
    total += len;
    result.ciphertext.resize(static_cast<size_t>(total));
    if (EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, 16, result.tag.data()) != 1) throw std::runtime_error("encrypt tag failed");
    EVP_CIPHER_CTX_free(ctx);
    return result;
}

static size_t curl_write(char* ptr, size_t size, size_t nmemb, void* userdata) {
    auto* out = static_cast<std::string*>(userdata);
    out->append(ptr, size * nmemb);
    return size * nmemb;
}

class CouchbaseQuery {
public:
    explicit CouchbaseQuery(Config cfg) : cfg_(std::move(cfg)) {}

    json execute(const std::string& statement, const json& params = json::object()) {
        CURL* curl = curl_easy_init();
        if (!curl) throw std::runtime_error("curl init failed");
        json body = params;
        body["statement"] = statement;
        std::string payload = body.dump();
        std::string response;
        struct curl_slist* headers = nullptr;
        headers = curl_slist_append(headers, "Content-Type: application/json");
        curl_easy_setopt(curl, CURLOPT_URL, cfg_.query_url.c_str());
        curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
        curl_easy_setopt(curl, CURLOPT_POST, 1L);
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, payload.c_str());
        curl_easy_setopt(curl, CURLOPT_POSTFIELDSIZE, payload.size());
        curl_easy_setopt(curl, CURLOPT_USERNAME, cfg_.username.c_str());
        curl_easy_setopt(curl, CURLOPT_PASSWORD, cfg_.password.c_str());
        curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, curl_write);
        curl_easy_setopt(curl, CURLOPT_WRITEDATA, &response);
        curl_easy_setopt(curl, CURLOPT_TIMEOUT, 30L);
        if (!cfg_.tls_verify) {
            curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);
            curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
        }
        CURLcode rc = curl_easy_perform(curl);
        long http_code = 0;
        curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);
        curl_slist_free_all(headers);
        curl_easy_cleanup(curl);
        if (rc != CURLE_OK) throw std::runtime_error(std::string("curl failed: ") + curl_easy_strerror(rc));
        if (http_code < 200 || http_code >= 300) throw std::runtime_error("query http " + std::to_string(http_code) + ": " + response);
        json parsed = json::parse(response);
        if (parsed.value("status", "") != "success") {
            throw std::runtime_error("query failed: " + response);
        }
        return parsed;
    }

private:
    Config cfg_;
};

static std::string keyspace(const Config& cfg, const std::string& collection) {
    return "`" + cfg.bucket + "`.`" + cfg.scope + "`.`" + collection + "`";
}

static bool env_bool(const char* name, bool fallback) {
    std::string value = env_or(name, fallback ? "true" : "false");
    for (char& c : value) c = static_cast<char>(std::tolower(c));
    return value == "1" || value == "true" || value == "yes" || value == "on";
}

static Config load_config() {
    Config cfg;
    cfg.connstr = env_required("COUCHBASE_CONNSTR");
    cfg.query_url = env_or("COUCHBASE_QUERY_URL", query_url_from_connstr(cfg.connstr));
    cfg.username = env_required("COUCHBASE_USERNAME");
    cfg.password = env_required("COUCHBASE_PASSWORD");
    cfg.bucket = env_or("COUCHBASE_BUCKET", "kryptok");
    cfg.scope = env_or("COUCHBASE_SCOPE", "app");
    cfg.token_hash_salt = env_required("TOKEN_HASH_SALT");
    cfg.key_wrap_secret_b64 = env_required("KEY_WRAP_SECRET_B64");
    cfg.poll_interval_ms = std::stoi(env_or("POLL_INTERVAL_MS", "1000"));
    cfg.tls_verify = env_bool("COUCHBASE_TLS_VERIFY", true);
    return cfg;
}


static std::string json_string(const json& value, const std::string& key, const std::string& fallback) {
    if (!value.contains(key) || value.at(key).is_null()) return fallback;
    return value.at(key).get<std::string>();
}

static json json_array_or_empty(const json& value, const std::string& key) {
    if (!value.contains(key) || value.at(key).is_null() || !value.at(key).is_array()) return json::array();
    return value.at(key);
}

static json find_ready(CouchbaseQuery& db, const Config& cfg) {
    std::string stmt = "SELECT META(t).id AS id, META(t).cas AS cas, t.* FROM " + keyspace(cfg, "transactions") +
                       " AS t WHERE t.state = 'Ready' ORDER BY t.created_at_epoch ASC LIMIT 1";
    json res = db.execute(stmt);
    if (res["results"].empty()) return json();
    return res["results"][0];
}

static json claim_ready(CouchbaseQuery& db, const Config& cfg, const json& row) {
    std::string stmt = "UPDATE " + keyspace(cfg, "transactions") +
                       " AS t USE KEYS $doc_id SET t.state = 'Tokenizing', t.updated_at = $updated_at "
                       "WHERE META(t).cas = $cas AND t.state = 'Ready' RETURNING META(t).id AS id, t.*";
    json params = {
        {"$doc_id", row.at("id")},
        {"$cas", row.at("cas")},
        {"$updated_at", iso_now()},
    };
    json res = db.execute(stmt, params);
    if (res["results"].empty()) return json();
    return res["results"][0];
}

static json get_one(CouchbaseQuery& db, const Config& cfg, const std::string& collection, const std::string& doc_id) {
    std::string stmt = "SELECT d.* FROM " + keyspace(cfg, collection) + " AS d USE KEYS $doc_id";
    json res = db.execute(stmt, {{"$doc_id", doc_id}});
    if (res["results"].empty()) throw std::runtime_error("missing document " + doc_id);
    return res["results"][0];
}

static void upsert_doc(CouchbaseQuery& db, const Config& cfg, const std::string& collection, const std::string& doc_id, const json& doc, int ttl_seconds) {
    std::string stmt = "UPSERT INTO " + keyspace(cfg, collection) + " (KEY, VALUE, OPTIONS) VALUES ($doc_id, $doc, {\"expiration\": " + std::to_string(ttl_seconds) + "})";
    db.execute(stmt, {{"$doc_id", doc_id}, {"$doc", doc}});
}

static void update_error(CouchbaseQuery& db, const Config& cfg, const std::string& tx_id, const std::string& code, const std::string& message) {
    std::string stmt = "UPDATE " + keyspace(cfg, "transactions") +
                       " AS t USE KEYS $doc_id SET t.state='Error', t.error_code=$code, t.error_message=$message, t.error_at=$at, t.updated_at=$at";
    db.execute(stmt, {{"$doc_id", tx_id}, {"$code", code}, {"$message", message.substr(0, 500)}, {"$at", iso_now()}});
}

static void process_one(CouchbaseQuery& db, const Config& cfg) {
    json ready = find_ready(db, cfg);
    if (ready.is_null()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(cfg.poll_interval_ms));
        return;
    }
    json tx = claim_ready(db, cfg, ready);
    if (tx.is_null()) return;
    std::string tx_id = tx.at("id").get<std::string>();
    try {
        std::string op_id = tx.at("op_id").get<std::string>();
        int64_t expires_at = tx.at("expires_at_epoch").get<int64_t>();
        int ttl_seconds = static_cast<int>(std::max<int64_t>(1, (expires_at - now_ms()) / 1000));
        json upload = get_one(db, cfg, "uploads", tx.at("upload_doc_id").get<std::string>());
        std::vector<unsigned char> plaintext = b64_decode(upload.at("content_b64").get<std::string>());
        std::vector<unsigned char> data_key = random_bytes(32);
        std::string token = hex(random_bytes(64));
        std::string part_a = token.substr(0, token.size() / 2);
        std::string part_b = token.substr(token.size() / 2);
        std::string cipher_id = "cipher::" + sha512_hex(part_a + cfg.token_hash_salt);
        std::string key_id = "key::" + sha512_hex(part_b + cfg.token_hash_salt);
        std::string aad = "op::" + op_id;

        GcmResult encrypted = aes_gcm_encrypt(data_key, plaintext, aad);
        std::vector<unsigned char> master = b64_decode(cfg.key_wrap_secret_b64);
        if (master.size() != 32) throw std::runtime_error("KEY_WRAP_SECRET_B64 must decode to 32 bytes");
        GcmResult wrapped = aes_gcm_encrypt(master, data_key, aad);

        json cipher_doc = {
            {"type", "ciphertext"},
            {"op_id", op_id},
            {"filename", json_string(tx, "original_filename", "kryptok.bin")},
            {"content_type", json_string(tx, "content_type", "application/octet-stream")},
            {"mode", json_string(tx, "mode", "anonimo")},
            {"owner_subject", json_string(tx, "owner_subject", "")},
            {"allowed_subjects", json_array_or_empty(tx, "allowed_subjects")},
            {"nonce_b64", b64_encode(encrypted.nonce)},
            {"tag_b64", b64_encode(encrypted.tag)},
            {"ciphertext_b64", b64_encode(encrypted.ciphertext)},
            {"aad", aad},
            {"created_at", iso_now()},
            {"expires_at_epoch", expires_at},
        };
        json key_doc = {
            {"type", "wrapped_key"},
            {"op_id", op_id},
            {"wrap_nonce_b64", b64_encode(wrapped.nonce)},
            {"wrap_tag_b64", b64_encode(wrapped.tag)},
            {"wrapped_key_b64", b64_encode(wrapped.ciphertext)},
            {"aad", aad},
            {"created_at", iso_now()},
            {"expires_at_epoch", expires_at},
        };
        json token_source = {
            {"type", "token_source"},
            {"op_id", op_id},
            {"state", "tokenized"},
            {"token", token},
            {"expires_at_epoch", expires_at},
        };
        upsert_doc(db, cfg, "ciphertexts", cipher_id, cipher_doc, ttl_seconds);
        upsert_doc(db, cfg, "keys", key_id, key_doc, ttl_seconds);
        upsert_doc(db, cfg, "uploads", tx.at("upload_doc_id").get<std::string>(), token_source, ttl_seconds);

        std::string stmt = "UPDATE " + keyspace(cfg, "transactions") +
                           " AS t USE KEYS $doc_id SET t.state='Tokenized', t.token_part_a=$part_a, t.token_part_b=$part_b, "
                           "t.cipher_doc_id=$cipher_id, t.key_doc_id=$key_id, t.updated_at=$updated_at WHERE t.state='Tokenizing'";
        db.execute(stmt, {
            {"$doc_id", tx_id},
            {"$part_a", part_a},
            {"$part_b", part_b},
            {"$cipher_id", cipher_id},
            {"$key_id", key_id},
            {"$updated_at", iso_now()},
        });
        std::cout << "{\"op_id\":\"" << op_id << "\",\"event\":\"tokenized\",\"state\":\"Tokenized\",\"bytes\":" << plaintext.size() << "}" << std::endl;
    } catch (const std::exception& exc) {
        update_error(db, cfg, tx_id, "TOKENIZER_ERROR", exc.what());
        std::cerr << "{\"event\":\"error\",\"error\":\"" << exc.what() << "\"}" << std::endl;
    }
}

int main() {
    try {
        curl_global_init(CURL_GLOBAL_DEFAULT);
        Config cfg = load_config();
        CouchbaseQuery db(cfg);
        while (true) process_one(db, cfg);
    } catch (const std::exception& exc) {
        std::cerr << "{\"event\":\"fatal\",\"error\":\"" << exc.what() << "\"}" << std::endl;
        return 1;
    }
}

