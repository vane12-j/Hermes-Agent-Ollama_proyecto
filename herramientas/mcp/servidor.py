#!/usr/bin/env python3
"""Servidor MCP para administrar MikroTik mediante herramientas autorizadas."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from auditoria import auditar_llamada
from mcp.types import ToolAnnotations


# Rutas del proyecto
RAIZ = Path(__file__).resolve().parents[2]
PYTHON_TOOLS = RAIZ / "herramientas" / "python"
ANSIBLE_DIR = RAIZ / "herramientas" / "ansible"
INVENTARIO = ANSIBLE_DIR / "inventory" / "hosts.yml"
PLAYBOOKS = ANSIBLE_DIR / "playbooks"

# Se conserva el nombre utilizado actualmente en Hermes.
mcp = FastMCP("mikrotik")


# Catálogo permitido
PYTHON_PERMITIDAS = {
    "consultar_interfaces.py",
    "consultar_direcciones_ip.py",
    "configurar_identidad.py",
    "comprobar_conectividad.py",
}

ANSIBLE_PERMITIDAS = {
    "router_status.yml",
    "router_config.yml",
    "router_validation.yml",
}


def cargar_entorno():
    """Carga las variables del sistema y complementa con .env."""
    entorno = os.environ.copy()
    archivo = RAIZ / ".env"

    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()

            if not linea or linea.startswith("#") or "=" not in linea:
                continue

            clave, _, valor = linea.partition("=")
            entorno.setdefault(
                clave.strip(),
                valor.strip().strip('"').strip("'")
            )

    return entorno


def validar_entorno(entorno):
    """Verifica las variables necesarias para la conexión."""
    requeridas = ["MT_HOST", "MT_USER", "MT_PASS"]
    faltantes = [v for v in requeridas if not entorno.get(v)]

    if faltantes:
        return {
            "success": False,
            "error": f"Faltan variables: {', '.join(faltantes)}"
        }

    try:
        puerto = int(entorno.get("MT_PORT", "22"))

        if not 1 <= puerto <= 65535:
            raise ValueError

    except ValueError:
        return {
            "success": False,
            "error": "MT_PORT debe ser un puerto entre 1 y 65535."
        }

    return None


def validar_confirmacion(confirmacion_operador):
    """Requiere autorización explícita del operador."""
    return (
        isinstance(confirmacion_operador, str)
        and confirmacion_operador.strip().upper() == "SI"
    )


def validar_parametros(identidad, interfaz, comentario):
    """Valida los parámetros antes de enviarlos a RouterOS."""

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", identidad):
        return "Identidad inválida."

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", interfaz):
        return "Nombre de interfaz inválido."

    if not re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}", comentario):
        return "Comentario inválido."

    return None

def respuesta_sin_confirmacion(herramienta: str, cambios: dict) -> dict:
    """Devuelve una propuesta sin ejecutar modificaciones."""

    return {
        "success": False,
        "tool": herramienta,
        "estado": "pendiente_confirmacion",
        "requires_confirmation": True,
        "cambio_aplicado": False,
        "cambios_propuestos": cambios,
        "mensaje": (
            "No se realizó ningún cambio. "
            "Se requiere la aprobación explícita del operador."
        )
    }

def ejecutar_python(nombre, argumentos=None):
    """Ejecuta exclusivamente scripts Python autorizados."""

    if nombre not in PYTHON_PERMITIDAS:
        return {"success": False, "error": "Herramienta no autorizada."}

    archivo = PYTHON_TOOLS / nombre

    if not archivo.is_file():
        return {"success": False, "error": f"No existe {nombre}."}

    entorno = cargar_entorno()
    error = validar_entorno(entorno)

    if error:
        return error

    try:
        resultado = subprocess.run(
            [sys.executable, str(archivo), *(argumentos or [])],
            cwd=str(RAIZ),
            env=entorno,
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )

        try:
            datos = json.loads(resultado.stdout)

            if isinstance(datos, dict):
                datos["exit_code"] = resultado.returncode
                return datos

            return {
                "success": resultado.returncode == 0,
                "tool": nombre,
                "data": datos,
                "exit_code": resultado.returncode,
            }

        except json.JSONDecodeError:
            return {
                "success": False,
                "tool": nombre,
                "error": "El script no devolvió JSON válido.",
                "exit_code": resultado.returncode,
                "stdout": resultado.stdout[-8000:],
                "stderr": resultado.stderr[-4000:],
            }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "tool": nombre,
            "error": "Tiempo de espera agotado."
        }

    except Exception as error:
        return {
            "success": False,
            "tool": nombre,
            "error": str(error)
        }


def ejecutar_ansible(nombre, variables=None):
    """Ejecuta únicamente playbooks autorizados."""

    if nombre not in ANSIBLE_PERMITIDAS:
        return {"success": False, "error": "Playbook no autorizado."}

    archivo = PLAYBOOKS / nombre

    if not archivo.is_file() or not INVENTARIO.is_file():
        return {
            "success": False,
            "error": "No se encontró el playbook o inventario."
        }

    entorno = cargar_entorno()
    error = validar_entorno(entorno)

    if error:
        return error

    ejecutable = shutil.which("ansible-playbook")

    if not ejecutable:
        candidato = Path(sys.executable).parent / "ansible-playbook"

        if candidato.is_file():
            ejecutable = str(candidato)

    if not ejecutable:
        return {
            "success": False,
            "error": "No se encontró ansible-playbook."
        }

    comando = [
        ejecutable,
        "-i", str(INVENTARIO),
        str(archivo),
    ]

    if variables:
        comando.extend([
            "--extra-vars",
            json.dumps(variables, ensure_ascii=False),
        ])

    entorno["ANSIBLE_NOCOLOR"] = "1"

    try:
        resultado = subprocess.run(
            comando,
            cwd=str(ANSIBLE_DIR),
            env=entorno,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        return {
            "success": resultado.returncode == 0,
            "tool": nombre,
            "exit_code": resultado.returncode,
            "stdout": resultado.stdout[-12000:],
            "stderr": resultado.stderr[-6000:],
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "tool": nombre,
            "error": "Ansible superó el tiempo máximo de espera."
        }

    except Exception as error:
        return {
            "success": False,
            "tool": nombre,
            "error": str(error)
        }


# ==========================================================

# HERRAMIENTAS PYTHON
# ==========================================================

@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('consultar_interfaces', es_cambio=False)
def consultar_interfaces(instruccion_operador: str = "") -> dict:
    """Consulta las interfaces y sus estados en el MikroTik."""
    return ejecutar_python("consultar_interfaces.py")


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('consultar_direcciones_ip', es_cambio=False)
def consultar_direcciones_ip(instruccion_operador: str = "") -> dict:
    """Consulta las direcciones IP configuradas en el MikroTik."""
    return ejecutar_python("consultar_direcciones_ip.py")


# ==========================================================
# HERRAMIENTA: COMPROBAR CONECTIVIDAD
# PYTHON - LECTURA
# ==========================================================

@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada("comprobar_conectividad", es_cambio=False)
def comprobar_conectividad(
    destino: str,
    intentos: int = 3,
    instruccion_operador: str = ""
) -> dict:
    """Comprueba conectividad hacia una dirección IP autorizada."""

    if not 1 <= intentos <= 4:
        return {
            "success": False,
            "error": "Los intentos deben estar entre 1 y 4."
        }

    return ejecutar_python(
        "comprobar_conectividad.py",
        [
            "--destino", destino,
            "--intentos", str(intentos)
        ]
    )
@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('configurar_identidad', es_cambio=True)
def configurar_identidad(
    nombre: str,
    confirmacion_operador: str = "",
    instruccion_operador: str = "",
) -> dict:
    """Cambia la identidad del MikroTik con autorización del operador."""

    cambios = {
        "operacion": "Cambiar identidad",
        "identidad_nueva": nombre
    }

    if not validar_confirmacion(confirmacion_operador):
        return respuesta_sin_confirmacion(
            "configurar_identidad", cambios
        )

    error = validar_parametros(nombre, "ether1", "comentario")

    if error:
        return {"success": False, "error": error}

    return ejecutar_python(
        "configurar_identidad.py",
        ["--nombre", nombre, "--confirmar"]
    )


# ==========================================================
# HERRAMIENTAS ANSIBLE
# ==========================================================

@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('ansible_consultar_estado', es_cambio=False)
def ansible_consultar_estado(instruccion_operador: str = "") -> dict:
    """Consulta identidad y recursos del MikroTik mediante Ansible."""
    return ejecutar_ansible("router_status.yml")


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('ansible_configurar_router', es_cambio=True)
def ansible_configurar_router(
    router_identity: str = "Hermes-CHR",
    interface_name: str = "ether1",
    interface_comment: str = "Gestion Ansible - TAP",
    confirmacion_operador: str = "",
    instruccion_operador: str = "",
) -> dict:
    """Configura el router mediante Ansible con autorización."""

    cambios = {
        "operacion": "Configurar router",
        "identidad": router_identity,
        "interfaz": interface_name,
        "comentario": interface_comment
    }

    if not validar_confirmacion(confirmacion_operador):
        return respuesta_sin_confirmacion(
            "ansible_configurar_router", cambios
        )

    error = validar_parametros(
        router_identity, interface_name, interface_comment
    )

    if error:
        return {"success": False, "error": error}

    variables = {
        "router_identity": router_identity,
        "interface_name": interface_name,
        "interface_comment": interface_comment,
        "confirmacion_operador": "SI"
    }

    return ejecutar_ansible("router_config.yml", variables)


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=True
    )
)
@auditar_llamada('ansible_validar_y_corregir', es_cambio=True)
def ansible_validar_y_corregir(
    desired_identity: str = "Hermes-CHR",
    desired_interface: str = "ether1",
    desired_comment: str = "Gestion Ansible - TAP",
    confirmacion_operador: str = "",
    instruccion_operador: str = "",
) -> dict:
    """Valida y corrige la configuración con autorización."""

    cambios = {
        "operacion": "Validar y corregir configuración",
        "identidad": desired_identity,
        "interfaz": desired_interface,
        "comentario": desired_comment
    }

    if not validar_confirmacion(confirmacion_operador):
        return respuesta_sin_confirmacion(
            "ansible_validar_y_corregir", cambios
        )

    error = validar_parametros(
        desired_identity, desired_interface, desired_comment
    )

    if error:
        return {"success": False, "error": error}

    variables = {
        "desired_identity": desired_identity,
        "desired_interface": desired_interface,
        "desired_comment": desired_comment,
        "confirmacion_operador": "SI"
    }

    return ejecutar_ansible("router_validation.yml", variables)


# ==========================================================
# INICIO DEL SERVIDOR
# ==========================================================

if __name__ == "__main__":
    mcp.run(transport="stdio")
