# Kryptok

Kryptok tokeniza archivos cifrandolos con AES-256-GCM y entregando una imagen PNG que contiene el token completo mediante esteganografia LSB. El token conecta el documento cifrado con el documento de llave usando hashes derivados de dos mitades del token.

## Servicios

- `kryptok-gui`: interfaz web React con tema oscuro.
- `kryptok-api`: API FastAPI para upload, estados, imagenes, recuperacion y permisos.
- `kryptok-keycloak`: autenticacion JWT y usuarios de prueba.
- `kryptok-tokenizer`: worker C++ que cifra archivos y crea documentos de dato/llave.
- `kryptok-stego`: worker Python que genera la imagen portadora e inserta el token.

## Quickstart

1. Copia la configuracion:

   ```bash
   cp .env.example .env
   ```

2. Edita `.env` con Couchbase, `TOKEN_HASH_SALT` y `KEY_WRAP_SECRET_B64`.

3. Levanta el stack:

   ```bash
   docker compose up --build
   ```

4. Abre:

   - GUI: http://localhost:3000
   - API: http://localhost:8080/docs
   - Keycloak: http://localhost:8081

Usuarios de prueba del realm importado:

- `alice` / `Kryptok123!`
- `bob` / `Kryptok123!`

## Flujo

1. La API recibe el archivo y crea una transaccion `Uploading`, guarda el archivo base64 en Couchbase y pasa a `Ready`.
2. `kryptok-tokenizer` reclama la transaccion por CAS, cambia a `Tokenizing`, genera token y cifra con AES-256-GCM.
3. El dato cifrado se guarda en `ciphertexts` con id `cipher::<sha512(token_part_a + TOKEN_HASH_SALT)>`.
4. La llave AES se envuelve con `KEY_WRAP_SECRET_B64` y se guarda en `keys` con id `key::<sha512(token_part_b + TOKEN_HASH_SALT)>`.
5. El worker reemplaza el upload temporal con el token completo y pasa la transaccion a `Tokenized`.
6. `kryptok-stego` reclama `Tokenized`, genera una imagen portadora, esconde el token y guarda la imagen en la transaccion.
7. Para recuperar, el usuario sube solo la imagen. La API extrae el token, valida permisos y reconstruye el archivo.

Los diagramas de arquitectura y maquina de estados estan en [docs/architecture.md](docs/architecture.md).

## Modos

- `anonimo`: cualquiera con la imagen puede recuperar el archivo mientras no expire.
- `private`: requiere JWT de Keycloak. Recupera el propietario o usuarios explicitamente compartidos.

## Limites v1

Por decision de v1, los bytes cifrados viven en Couchbase. Para evitar documentos grandes, el limite default de archivo es `10MiB` y el de imagen es `4MiB`. Si se necesitan archivos mayores, la siguiente evolucion es mover bytes a storage externo y dejar Couchbase como metadata/TTL.

