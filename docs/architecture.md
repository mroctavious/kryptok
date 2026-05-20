# Arquitectura Kryptok

## Diagrama de contenedores

```mermaid
flowchart LR
  user[Usuario / navegador]
  cloudflare[Cloudflare Tunnel<br/>kryptok.org]
  edge[kryptok-edge<br/>Nginx reverse proxy<br/>:8088]
  gui[kryptok-gui<br/>React + Nginx<br/>:3000]
  api[kryptok-api<br/>FastAPI<br/>:8080]
  keycloak[kryptok-keycloak<br/>OIDC/JWT<br/>:8081]
  tokenizer[kryptok-tokenizer<br/>Worker C++]
  stego[kryptok-stego<br/>Worker Python]
  couch[(Couchbase Capella<br/>bucket kryptok)]
  randomImage[Random image API<br/>api-ninjas opcional]

  user -->|HTTPS /gui| cloudflare
  cloudflare -->|Tunnel HTTP| edge

  edge -->|/gui/| gui
  edge -->|/api/| api
  edge -->|/keycloak/, /realms/, /resources/| keycloak

  gui -->|REST /api| edge
  gui -->|OIDC auth code + PKCE| edge

  api -->|JWKS| keycloak
  api -->|transactions, uploads, ciphertexts, keys, audit| couch

  tokenizer -->|poll Ready, CAS a Tokenizing| couch
  tokenizer -->|AES-256-GCM + key wrap| couch

  stego -->|poll Tokenized, CAS a Imaging| couch
  stego -->|imagen base| randomImage
  stego -->|PNG con token esteganografiado| couch

  api -->|extrae token, valida permisos, recupera bytes| couch
```

Rutas publicas principales:

- `https://kryptok.org/gui/` -> `kryptok-gui:80`
- `https://kryptok.org/api/` -> `kryptok-api:8080`
- `https://kryptok.org/keycloak/` -> `kryptok-keycloak:8080`
- `https://kryptok.org/realms/` -> `kryptok-keycloak:8080/realms/`

## Maquina de estados

```mermaid
stateDiagram-v2
  direction LR

  [*] --> Uploading: POST /v1/tokenizations
  Uploading --> Ready: API guarda upload temporal
  Ready --> Tokenizing: tokenizer reclama por CAS FIFO
  Ready --> Ready: CAS falla, reintenta polling
  Tokenizing --> Tokenized: AES-256-GCM, ciphertext, key y token temporal
  Tokenizing --> Error: fallo cifrado, Couchbase o validacion
  Tokenized --> Imaging: stego reclama por CAS
  Tokenized --> Tokenized: CAS falla, reintenta polling
  Imaging --> Done: inserta token en PNG y guarda imagen
  Imaging --> Error: fallo imagen o esteganografia

  Done --> Recovering: POST /v1/recover con imagen portadora
  Recovering --> TokenExtracted: API extrae token del PNG
  TokenExtracted --> AuthzCheck: deriva ids y busca ciphertext/key
  AuthzCheck --> Decrypting: anonimo vigente o JWT permitido
  AuthzCheck --> Forbidden: privado sin JWT o sin permiso
  AuthzCheck --> Expired: TTL vencido o docs expirados
  AuthzCheck --> Error: token invalido o docs faltantes
  Decrypting --> Recovered: unwrap key y AES-256-GCM decrypt
  Decrypting --> Error: tag invalido o llave incorrecta

  Recovered --> [*]: retorna archivo original
  Forbidden --> [*]: 403
  Expired --> [*]: 410
  Error --> [*]: 4xx/5xx + audit
```

## Estados

`Uploading -> Ready -> Tokenizing -> Tokenized -> Imaging -> Done`

Cualquier worker puede pasar a `Error` con `error_code`, `error_message` y `error_at`.

`Expired` es una condicion logica cuando `expires_at_epoch` ya paso; la API responde `410 Gone` en recuperacion si los documentos ya vencieron o fueron removidos por TTL.

## Couchbase

Bucket: `kryptok`

Scope default: `app`

Collections:

- `transactions`: estado, propietario, TTL, permisos, imagen final y errores.
- `uploads`: upload base64 inicial; durante `Tokenized` contiene temporalmente el token fuente.
- `ciphertexts`: documento cifrado con metadata de archivo.
- `keys`: llave AES envuelta con la llave maestra local.
- `audit`: eventos operativos compactos.

Indices recomendados:

```sql
CREATE INDEX idx_transactions_state_created
ON `kryptok`.`app`.`transactions`(state, created_at_epoch)
WHERE state IS NOT MISSING;
```

## Seguridad

El token completo no se devuelve por API en estado final. Solo vive temporalmente en `uploads` para que `kryptok-stego` pueda construir la imagen. La recuperacion usa:

- `token_part_a` para ubicar el dato cifrado.
- `token_part_b` para ubicar la llave envuelta.
- `TOKEN_HASH_SALT` para endurecer ids derivados.
- `KEY_WRAP_SECRET_B64` para envolver/desenvolver la llave AES.

No se deben loguear tokens, llaves, payloads ni documentos base64.

