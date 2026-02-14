# consulta-direcciones-por-cliente

CLI en Python para consultar el endpoint **getAddressCustomer** a partir de un CSV con pares `(telefono, id_cliente)` y exportar resultados en:

- **NDJSON** (1 JSON por línea) → ideal para procesar con `jq`, `python`, BigQuery, etc.
- **JSON por customerId** (opcional) → ideal para adjuntar evidencia por caso.

---

## ¿Qué hace?

1. Lee un CSV de entrada con columnas configurables (por defecto: `telefono` e `id_cliente`).
2. Deduplica pares `(telefono, customerId)` para no repetir consultas.
3. Hace `GET` al endpoint:

`{base-host}{endpoint}?customerId=...&removeAddressStore=true|false`

4. Normaliza la lista de direcciones desde:

`BuscarDireccionClienteResponse.direcciones.direccion`

Soporta que `direccion` venga como:
- lista
- dict (single)
- o null

5. Escribe:
- `addresses.ndjson` (siempre)
- carpeta `addresses_json/` con `customerId.json` (si no usas `--no-per-file`)

---

## Requisitos

- Python **3.9+**
- `requests`

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip requests
```

---

## Uso

### Ejemplo básico (QA / sin TLS verify)

```bash
python3 consulta_direcciones_por_cliente.py \
  --base-host "https://QA_HOST" \
  --id-usuario "" \
  --input telefono_idcliente.csv \
  --remove-address-store \
  --out-ndjson addresses.ndjson \
  --out-dir addresses_json \
  --sleep 5 \
  --timeout 20
```

### Solo NDJSON (sin generar JSON por customerId)

```bash
python3 consulta_direcciones_por_cliente.py \
  --base-host "https://QA_HOST" \
  --input telefono_idcliente.csv \
  --remove-address-store \
  --no-per-file
```

### Habilitar verificación TLS

```bash
python3 consulta_direcciones_por_cliente.py \
  --base-host "https://PROD_HOST" \
  --input telefono_idcliente.csv \
  --verify-tls
```

### Cambiar nombres de columnas

Si tu CSV trae `telefono_11` e `id_cliente`:

```bash
python3 consulta_direcciones_por_cliente.py \
  --base-host "https://QA_HOST" \
  --input telefono_idcliente.csv \
  --tel-col telefono_11 \
  --id-col id_cliente
```

### Probar con pocas filas

```bash
python3 consulta_direcciones_por_cliente.py \
  --base-host "https://QA_HOST" \
  --input telefono_idcliente.csv \
  --max 10 \
  --sleep 1
```

---

## Parámetros

| Parámetro | Requerido | Default | Descripción |
|---|---:|---|---|
| `--input` | ❌ | `telefono_idcliente.csv` | CSV de entrada |
| `--tel-col` | ❌ | `telefono` | Columna del teléfono |
| `--id-col` | ❌ | `id_cliente` | Columna del customerId |
| `--base-host` | ✅ | — | Host base (QA/PROD) |
| `--endpoint` | ❌ | `/sellerapp/rest/service/broker/getAddressCustomer` | Path del endpoint |
| `--id-usuario` | ❌ | `""` | Se guarda en el output para trazabilidad |
| `--out-ndjson` | ❌ | `addresses.ndjson` | NDJSON de salida |
| `--out-dir` | ❌ | `addresses_json` | Directorio de JSON por customerId |
| `--no-per-file` | ❌ | off | No generar JSON por customerId |
| `--remove-address-store` | ❌ | off | Envía `removeAddressStore=true` |
| `--sleep` | ❌ | `10` | Segundos entre requests |
| `--timeout` | ❌ | `20` | Timeout por request |
| `--verify-tls` | ❌ | off | Habilita verificación TLS |
| `--max` | ❌ | `0` | Procesar solo N filas |

---

## Salidas

### NDJSON (`--out-ndjson`)

Cada línea contiene un objeto con:
- `numeroTel`, `customerId`, `requestUrl`
- `httpStatus`, `isSuccessful`
- `respuesta` (objeto Respuesta)
- `direcciones` (lista normalizada)
- `error` si hubo problema

### JSON por customerId (`--out-dir`)

`addresses_json/<customerId>.json`

Mismo contenido que la línea NDJSON, pero indentado para lectura.

---

## Tips

- Para validar rápido: `--max 10 --sleep 1`
- Para PROD: sube `--sleep` si hay rate limits.
- Procesa NDJSON con:

```bash
cat addresses.ndjson | jq '.customerId, (.direcciones|length)'
```
