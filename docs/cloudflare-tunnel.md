# Cloudflare Tunnel

## Opcion recomendada: un solo tunnel hacia Kryptok Edge

Kryptok incluye un proxy opcional `kryptok-edge` para publicar rutas por path:

| URL publica | Servicio interno |
| --- | --- |
| `/gui/` | `kryptok-gui:80` |
| `/api/` | `kryptok-api:8080` sin prefijo `/api` |
| `/keycloak/` | `kryptok-keycloak:8080` |

Variables sugeridas para `.env` cuando se publique por una sola URL:

```env
EDGE_PORT=8088
VITE_API_BASE_URL=/api
KEYCLOAK_PUBLIC_URL=/keycloak
```

Despues reconstruye la GUI porque esas variables son de build:

```bash
docker compose build kryptok-gui kryptok-edge
docker compose up -d kryptok-gui kryptok-edge
```

Si el navegador publico intenta llamar `localhost:8080` o `localhost:8081`, la GUI fue compilada con variables locales. Cambia `VITE_API_BASE_URL=/api` y `KEYCLOAK_PUBLIC_URL=/keycloak`, reconstruye `kryptok-gui`, y entra por `/gui/`.

Para login publico, el cliente `kryptok-gui` de Keycloak debe permitir estos redirects:

```text
https://kryptok.org/gui/*
http://kryptok.org/gui/*
http://localhost:8088/gui/*
http://localhost:3000/*
```

Keycloak debe arrancar con `--proxy-headers xforwarded` para publicar endpoints `https` cuando entra por Cloudflare.

`kryptok-edge` desactiva redirects absolutos para que Nginx no regrese `:8088` en `Location`. Cloudflare debe apuntar al servicio local `http://localhost:8088`, pero el usuario final nunca debe ver ese puerto.

Ejemplo de `cloudflared`:

```yaml
tunnel: kryptok
credentials-file: /etc/cloudflared/kryptok.json

ingress:
  - hostname: kryptok.example.com
    service: http://localhost:8088
  - service: http_status:404
```

Con eso:

- `https://kryptok.example.com/gui/`
- `https://kryptok.example.com/api/healthz`
- `https://kryptok.example.com/keycloak/`

## Mapeo directo por path

Si no usas `kryptok-edge`, Cloudflare puede mandar paths a puertos locales, pero los prefijos no siempre se eliminan. En ese caso `/api/v1/...` llegaria a FastAPI como `/api/v1/...` y no coincidiria con `/v1/...`. Por eso el proxy edge es el modo mas estable.

## Mapeo por subdominios

Tambien funciona sin proxy edge:

| Hostname | Servicio |
| --- | --- |
| `gui.example.com` | `http://localhost:3000` |
| `api.example.com` | `http://localhost:8080` |
| `keycloak.example.com` | `http://localhost:8081` |

Esta opcion evita prefijos y suele ser mas simple para Keycloak.

