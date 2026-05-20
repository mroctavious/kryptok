# Arquitectura Kryptok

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

