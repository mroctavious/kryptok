# API Kryptok

## Crear tokenizacion

```bash
curl -X POST http://localhost:8080/v1/tokenizations \
  -F file=@sample.pdf \
  -F mode=anonimo \
  -F ttl_value=1 \
  -F ttl_unit=hours
```

Respuesta:

```json
{
  "op_id": "uuid",
  "state": "Ready",
  "expires_at_epoch": 1770000000000
}
```

## Consultar estado

```bash
curl http://localhost:8080/v1/tokenizations/{op_id}
```

## Descargar imagen

```bash
curl -o kryptok.png http://localhost:8080/v1/tokenizations/{op_id}/image
```

Para privados, agregar `Authorization: Bearer <jwt>`.

## Recuperar archivo

```bash
curl -X POST http://localhost:8080/v1/recover \
  -F image=@kryptok.png \
  -o recovered.bin
```

## Compartir token privado

```bash
curl -X POST http://localhost:8080/v1/tokenizations/{op_id}/shares \
  -H "Authorization: Bearer <jwt-del-dueno>" \
  -H "Content-Type: application/json" \
  -d '{"allowed_subjects":["bob","bob@kryptok.local"]}'
```

