cmake_minimum_required(VERSION 3.20)
project(kryptok_tokenizer LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(OpenSSL REQUIRED)
find_package(CURL REQUIRED)

add_executable(kryptok-tokenizer src/main.cpp)
target_link_libraries(kryptok-tokenizer PRIVATE OpenSSL::Crypto CURL::libcurl)

