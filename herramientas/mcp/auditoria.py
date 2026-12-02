#!/usr/bin/env python3
"""Registro de auditoría de las sesiones del agente MCP."""

import json
import re
import uuid

from datetime import datetime
from functools import wraps
from inspect import signature
from pathlib import Path


RAIZ = Path(__file__).resolve().parents[2]
DIRECTORIO_REGISTROS = RAIZ / "registros"

ID_SESION = uuid.uuid4().hex
INICIO_SESION = datetime.now().astimezone()

ARCHIVO_REGISTRO = (
    f"sesion_{INICIO_SESION.strftime('%Y%m%d_%H%M%S')}_"
    f"{ID_SESION[:8]}.jsonl"
)


def proteger_datos(datos, clave=""):
    """Evita guardar contraseñas y claves privadas en los registros."""

    claves_sensibles = (
        "password",
        "passwd",
        "mt_pass",
        "secret",
        "token",
        "api_key",
        "private_key",
        "credential",
    )

    if any(x in clave.lower() for x in claves_sensibles):
        return "[REDACTADO]"

    if isinstance(datos, dict):
        return {
            k: proteger_datos(v, str(k))
            for k, v in datos.items()
        }

    if isinstance(datos, list):
        return [proteger_datos(v) for v in datos]

    return datos


def evaluar_verificacion(resultado, es_cambio):
    """Registra el estado de verificación informado por la herramienta."""

    if not es_cambio:
        return {
            "aplicable": False,
            "detalle": "Operación de lectura."
        }

    if not isinstance(resultado, dict):
        return {
            "aplicable": True,
            "verificada": False,
            "detalle": "No se recibió un resultado estructurado."
        }

    if resultado.get("estado") == "pendiente_confirmacion":
        return {
            "aplicable": True,
            "verificada": False,
            "detalle": "No se ejecutó el cambio por falta de autorización."
        }

    if "verificado" in resultado:
        return {
            "aplicable": True,
            "verificada": resultado["verificado"]
        }

    if resultado.get("success") is True and resultado.get("exit_code") == 0:
        return {
            "aplicable": True,
            "verificada": True,
            "detalle": (
                "Ansible finalizó correctamente; las tareas de lectura "
                "posterior y validación del playbook finalizaron sin error."
            )
        }

    return {
        "aplicable": True,
        "verificada": False,
        "detalle": "No se pudo confirmar la verificación."
    }


def escribir_registro(registro):
    """Agrega un evento al archivo de la sesión actual."""

    DIRECTORIO_REGISTROS.mkdir(
        parents=True,
        exist_ok=True
    )

    ruta = DIRECTORIO_REGISTROS / ARCHIVO_REGISTRO

    try:
        with ruta.open("a", encoding="utf-8") as archivo:
            archivo.write(
                json.dumps(
                    registro,
                    ensure_ascii=False,
                    default=str
                ) + "\n"
            )

    except OSError as error:
        # El fallo del registro no debe ocultar el resultado de la herramienta.
        import sys
        print(
            f"ERROR al escribir registro: {error}",
            file=sys.stderr
        )


def auditar_llamada(nombre_herramienta, es_cambio=False):
    """Registra parámetros, autorización, respuesta y verificación."""

    def decorar(funcion):
        firma = signature(funcion)

        @wraps(funcion)
        def envolver(*args, **kwargs):

            argumentos = firma.bind_partial(*args, **kwargs)
            parametros = dict(argumentos.arguments)

            instruccion = parametros.pop(
                "instruccion_operador",
                ""
            )

            confirmacion = parametros.pop(
                "confirmacion_operador",
                None
            )

            aprobada = (
                isinstance(confirmacion, str)
                and confirmacion.strip().upper() == "SI"
            )

            try:
                resultado = funcion(*args, **kwargs)

            except Exception as error:
                resultado = {
                    "success": False,
                    "error": str(error)
                }

                registro = crear_registro(
                    nombre_herramienta,
                    es_cambio,
                    instruccion,
                    parametros,
                    confirmacion,
                    aprobada,
                    resultado
                )

                escribir_registro(registro)
                raise

            registro = crear_registro(
                nombre_herramienta,
                es_cambio,
                instruccion,
                parametros,
                confirmacion,
                aprobada,
                resultado
            )

            escribir_registro(registro)

            return resultado

        return envolver

    return decorar


def crear_registro(
    herramienta,
    es_cambio,
    instruccion,
    parametros,
    confirmacion,
    aprobada,
    resultado
):
    """Construye el registro completo de una ejecución."""

    return {
        "fecha_hora": datetime.now().astimezone().isoformat(),
        "id_sesion": ID_SESION,
        "instruccion_operador": (
            instruccion
            if instruccion
            else "No proporcionada por Hermes."
        ),
        "herramienta_seleccionada": herramienta,
        "parametros": proteger_datos(parametros),
        "confirmacion": {
            "requerida": es_cambio,
            "valor_recibido": (
                confirmacion
                if confirmacion is not None
                else "No requerida"
            ),
            "aprobada": aprobada if es_cambio else None
        },
        "salida_json": proteger_datos(resultado),
        "verificacion": evaluar_verificacion(
            resultado,
            es_cambio
        )
    }
