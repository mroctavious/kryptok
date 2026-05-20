# Quickstart operativo

## 1. Configuracion

```bash
cp .env.example .env
openssl rand -base64 32
```

Coloca el resultado en `KEY_WRAP_SECRET_B64`. Configura tambien:

- `COUCHBASE_CONNSTR`
- `COUCHBASE_USERNAME`
- `COUCHBASE_PASSWORD`
- `COUCHBASE_BUCKET`
- `TOKEN_HASH_SALT`
- `API_NINJAS_KEY` opcional

## 2. Inicializar Couchbase

El bucket debe existir. El script crea el scope, collections e indice si el usuario tiene permisos de administracion sobre el bucket.

```bash
docker build -t kryptok-api:local ./api
docker run --rm --env-file .env -v "$PWD/scripts:/scripts:ro" kryptok-api:local python /scripts/init_couchbase.py
```

Si el usuario de Couchbase no puede administrar collections, crea manualmente:

- scope `app`
- collections `transactions`, `uploads`, `ciphertexts`, `keys`, `audit`
- indice `idx_transactions_state_created` sobre `transactions(state, created_at_epoch)`

## 3. Levantar servicios

```bash
docker compose up --build
```

## 4. Prueba manual

1. Abre http://localhost:3000.
2. Sube un archivo en modo `Anonimo`.
3. Espera estado `Done`.
4. Descarga la imagen PNG.
5. Sube la imagen en `Recover`.

Para privados, entra como `alice`, tokeniza en modo `Privado`, comparte con `bob`, cierra sesion y recupera como `bob`.

