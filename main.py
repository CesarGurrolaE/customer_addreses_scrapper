#!/usr/bin/env python3
"""
consulta_direcciones_por_cliente.py

Lee un CSV con pares (telefono, id_cliente) y consulta el endpoint
`getAddressCustomer` para obtener direcciones asociadas al cliente.

Genera:
- Un archivo NDJSON (1 línea JSON por request) para procesar a gran escala.
- (Opcional) Un archivo JSON por customerId dentro de un directorio.

Motivación:
- En incidentes/soporte, suele existir un CSV con teléfono y/o customerId.
  Este script automatiza la consulta a Middleware/SOMS y deja evidencia auditable
  (URL, status HTTP, payload normalizado y errores).

Compatibilidad:
- Python 3.9+ (evita sintaxis de 3.10 como `str | None`)
"""

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import requests
import urllib3


# ----------------------------
# Helpers
# ----------------------------

def build_url(base_host: str, endpoint: str, customer_id: str, remove_address_store: bool) -> str:
    params = {
        "customerId": customer_id,
        "removeAddressStore": "true" if remove_address_store else "false",
    }
    if base_host.endswith("/") and endpoint.startswith("/"):
        base_host = base_host[:-1]
    return "{}{}?{}".format(base_host, endpoint, urlencode(params))


def safe_get(obj: Any, path: List[str]) -> Any:
    cur = obj
    for k in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def normalize_direcciones(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Normaliza:
      payload["BuscarDireccionClienteResponse"]["direcciones"]["direccion"]
    A una lista de dicts, soportando:
    - None -> []
    - dict -> [dict]
    - list[dict] -> list
    """
    direcciones = safe_get(payload, ["BuscarDireccionClienteResponse", "direcciones", "direccion"])
    if direcciones is None:
        return []
    if isinstance(direcciones, list):
        return [d for d in direcciones if isinstance(d, dict)]
    if isinstance(direcciones, dict):
        return [direcciones]
    return []


def read_pairs_from_csv(
    input_csv: Path,
    tel_col: str,
    id_col: str,
) -> List[Dict[str, str]]:
    """
    Lee el CSV y devuelve lista de dicts:
      {"telefono": "...", "customerId": "..."}
    """
    out: List[Dict[str, str]] = []

    with input_csv.open("r", newline="", encoding="utf-8", errors="ignore") as f_in:
        reader = csv.DictReader(f_in)
        headers = reader.fieldnames or []
        if tel_col not in headers or id_col not in headers:
            raise SystemExit(
                "CSV inválido. Headers: {}. Se esperaban columnas '{}' y '{}'.".format(headers, tel_col, id_col)
            )

        for row in reader:
            tel = (row.get(tel_col) or "").strip()
            cid = (row.get(id_col) or "").strip()
            if not tel or not cid:
                continue
            out.append({"telefono": tel, "customerId": cid})

    return out


# ----------------------------
# Main
# ----------------------------

def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Consulta getAddressCustomer por customerId desde un CSV (telefono,id_cliente) y exporta NDJSON/JSON."
    )

    ap.add_argument("--input", default="telefono_idcliente.csv",
                    help="CSV de entrada (default: telefono_idcliente.csv)")
    ap.add_argument("--tel-col", default="telefono",
                    help="Nombre de columna del teléfono en el CSV (default: telefono)")
    ap.add_argument("--id-col", default="id_cliente",
                    help="Nombre de columna del customerId/id_cliente en el CSV (default: id_cliente)")

    ap.add_argument("--base-host", required=True,
                    help="Host base (QA/PROD). Ej: https://mi-host.com")
    ap.add_argument("--endpoint", default="/sellerapp/rest/service/broker/getAddressCustomer",
                    help="Path del endpoint (default: /sellerapp/rest/service/broker/getAddressCustomer)")

    ap.add_argument("--id-usuario",required=True, default="",
                    help="idUsuario para trazabilidad (se guarda en outputs). No se usa en query params.")

    ap.add_argument("--out-ndjson", default="addresses.ndjson",
                    help="Archivo NDJSON de salida (default: addresses.ndjson)")
    ap.add_argument("--out-dir", default="addresses_json",
                    help="Directorio para JSON por customerId (default: addresses_json)")
    ap.add_argument("--no-per-file", action="store_true",
                    help="No generar JSON por customerId (solo NDJSON)")

    ap.add_argument("--remove-address-store", action="store_true",
                    help="Enviar removeAddressStore=true (default: false si no se pasa)")

    ap.add_argument("--sleep", type=int, default=10,
                    help="Segundos entre requests (default: 10)")
    ap.add_argument("--timeout", type=int, default=20,
                    help="Timeout por request en segundos (default: 20)")
    ap.add_argument("--verify-tls", action="store_true", default=False,
                    help="Habilita verificación TLS (por defecto deshabilitada)")
    ap.add_argument("--max", type=int, default=0,
                    help="Procesar solo N filas (0 = todas). Útil para pruebas.")

    return ap.parse_args()


def main() -> None:
    args = parse_args()

    input_csv = Path(args.input)
    if not input_csv.exists():
        raise SystemExit("No existe el input: {}".format(input_csv))

    out_ndjson = Path(args.out_ndjson)
    out_dir = Path(args.out_dir)

    # TLS verify off por defecto (como tu script original). Si verify-tls no se pasó, se deshabilita warning.
    verify_tls = bool(args.verify_tls)
    if not verify_tls:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # Leer pares
    pairs = read_pairs_from_csv(input_csv, args.tel_col, args.id_col)
    if not pairs:
        raise SystemExit("No se encontraron pares (telefono, id_cliente) en el CSV.")

    if args.max and args.max > 0:
        pairs = pairs[: args.max]

    if not args.no_per_file:
        out_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({"Accept": "application/json"})

    seen = set()

    with out_ndjson.open("w", encoding="utf-8") as f_nd:
        for idx, item in enumerate(pairs, start=1):
            telefono = item["telefono"]
            customer_id = item["customerId"]

            key = (telefono, customer_id)
            if key in seen:
                continue
            seen.add(key)

            url = build_url(args.base_host, args.endpoint, customer_id, args.remove_address_store)

            print("[{}] GET {} (tel={}, customerId={})".format(idx, url, telefono, customer_id), flush=True)

            out_obj: Dict[str, Any] = {
                "idUsuario": args.id_usuario,
                "numeroTel": telefono,
                "customerId": customer_id,
                "requestUrl": url,
                "isSuccessful": False,
                "httpStatus": None,
                "respuesta": None,
                "direcciones": [],
                "error": None,
            }

            try:
                resp = session.get(url, timeout=args.timeout, verify=verify_tls)
                out_obj["httpStatus"] = resp.status_code

                if not resp.ok:
                    out_obj["error"] = (resp.text or "")[:300]
                else:
                    try:
                        payload = resp.json()
                    except json.JSONDecodeError:
                        payload = None
                        out_obj["error"] = "Respuesta no es JSON"

                    if payload:
                        out_obj["isSuccessful"] = bool(payload.get("isSuccessful", False))
                        out_obj["respuesta"] = payload.get("Respuesta")
                        out_obj["direcciones"] = normalize_direcciones(payload)

            except requests.RequestException as e:
                out_obj["error"] = "{}: {}".format(e.__class__.__name__, e)

            # NDJSON (siempre)
            f_nd.write(json.dumps(out_obj, ensure_ascii=False) + "\n")
            f_nd.flush()

            # JSON por customerId (opcional)
            if not args.no_per_file:
                out_path = out_dir / "{}.json".format(customer_id)
                out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")

            time.sleep(args.sleep)

    print("Listo: {} y {}{}".format(
        out_ndjson,
        out_dir,
        " (per-file deshabilitado)" if args.no_per_file else ""
    ), flush=True)


if __name__ == "__main__":
    main()
