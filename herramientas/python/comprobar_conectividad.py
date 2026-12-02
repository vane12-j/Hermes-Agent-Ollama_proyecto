#!/usr/bin/env python3
"""Comprueba conectividad hacia destinos autorizados del laboratorio."""

import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys


def responder(datos, codigo=0):
    print(json.dumps(datos, ensure_ascii=False, indent=2))
    sys.exit(codigo)


def main():
    parser = argparse.ArgumentParser(
        description="Comprueba la conectividad hacia un destino autorizado."
    )

    parser.add_argument(
        "--destino",
        required=True,
        help="Dirección IP autorizada que se desea comprobar."
    )

    parser.add_argument(
        "--intentos",
        type=int,
        default=3,
        help="Cantidad de intentos de ping, entre 1 y 4."
    )

    args = parser.parse_args()

    if not 1 <= args.intentos <= 4:
        responder({
            "success": False,
            "exito": False,
            "error": "Los intentos deben estar entre 1 y 4."
        }, 1)

    try:
        destino = str(ipaddress.ip_address(args.destino))
    except ValueError:
        responder({
            "success": False,
            "exito": False,
            "error": "La dirección IP proporcionada no es válida."
        }, 1)

    # Lista cerrada de destinos permitidos.
    autorizados = os.getenv("ALLOWED_PING_TARGETS", "")

    lista_autorizada = {
        elemento.strip()
        for elemento in autorizados.split(",")
        if elemento.strip()
    }

    if destino not in lista_autorizada:
        responder({
            "success": False,
            "exito": False,
            "tool": "comprobar_conectividad",
            "destino": destino,
            "error": "El destino no está autorizado en el inventario."
        }, 1)

    ejecutable = shutil.which("ping")

    if not ejecutable:
        responder({
            "success": False,
            "exito": False,
            "error": "No se encontró el comando ping en el host Linux."
        }, 1)

    try:
        resultado = subprocess.run(
            [
                ejecutable,
                "-c", str(args.intentos),
                "-W", "2",
                destino
            ],
            capture_output=True,
            text=True,
            timeout=args.intentos * 3 + 3,
            check=False
        )

    except subprocess.TimeoutExpired:
        responder({
            "success": False,
            "exito": False,
            "tool": "comprobar_conectividad",
            "destino": destino,
            "intentos": args.intentos,
            "respuestas": 0,
            "alcanzable": False,
            "error": "Tiempo de espera agotado."
        }, 1)

    coincidencia = re.search(
        r"(\d+)\s+received",
        resultado.stdout + resultado.stderr,
        re.IGNORECASE
    )

    respuestas = (
        int(coincidencia.group(1))
        if coincidencia
        else 0
    )

    alcanzable = resultado.returncode == 0

    responder({
        "tool": "comprobar_conectividad",
        "destino": destino,
        "intentos": args.intentos,
        "respuestas": respuestas,
        "alcanzable": alcanzable,
        "success": alcanzable,
        "exito": alcanzable,
        "mensaje": (
            "El destino respondió al ping."
            if alcanzable
            else "El destino no respondió al ping."
        )
    }, 0 if alcanzable else 1)


if __name__ == "__main__":
    main()
