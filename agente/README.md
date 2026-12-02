# Integración del agente con el catálogo MCP

El agente utilizado en el proyecto es Hermes Agent con Ollama y el modelo Qwen 2.5 3B. El servidor MCP del catálogo se encuentra en `herramientas/mcp/servidor.py` y utiliza transporte `stdio`.

## Preparar el entorno

Desde la raíz del repositorio:

```bash
source .venv/bin/activate
pip install -r requirements.txt
ansible-galaxy collection install -r herramientas/ansible/requirements.yml
```

Crear `.env` a partir de `.env.example` y completar las variables localmente. No copiar `.env` al ZIP de entrega ni subirlo al repositorio.

## Comando del servidor MCP

El comando que debe registrar el cliente MCP de Hermes es:

```bash
python /RUTA/ABSOLUTA/proyecto_redesProgramables/herramientas/mcp/servidor.py
```

Debe configurarse como servidor local `stdio`, utilizando el mismo Python del entorno virtual donde se instalaron `mcp`, Netmiko y las dependencias del proyecto. La ruta debe sustituirse por la ubicación real del repositorio en el equipo de control.

La ubicación y sintaxis exactas de la configuración MCP dependen de la versión de Hermes instalada. Después de registrarlo, comprobar desde Hermes que aparecen las seis herramientas descritas en el catálogo.

## Herramientas expuestas

| Herramienta MCP | Tipo | Función |
|---|---|---|
| `consultar_interfaces` | Lectura Python | Consulta interfaces del MikroTik. |
| `consultar_direcciones_ip` | Lectura Python | Consulta direcciones IP. |
| `comprobar_conectividad` | Lectura Python | Comprueba conectividad hacia una IP autorizada.
| `configurar_identidad` | Cambio Python | Cambia identidad con confirmación. |
| `ansible_consultar_estado` | Lectura Ansible | Ejecuta `router_status.yml`. |
| `ansible_configurar_router` | Cambio Ansible | Ejecuta `router_config.yml`. |
| `ansible_validar_y_corregir` | Cambio Ansible | Ejecuta `router_validation.yml` de forma idempotente. |

## Regla obligatoria de confirmación

Para cualquier herramienta de cambio, Hermes debe mostrar al operador los parámetros y el efecto esperado y esperar una respuesta afirmativa explícita. Solo después de recibirla debe volver a llamar la herramienta con `confirmacion_operador="SI"`. Si no recibe aprobación, debe detener el flujo. El servidor también rechaza la ejecución de cambios cuando ese parámetro no contiene `SI`.

## Prueba del servidor

Ejecutar manualmente el servidor solo sirve para comprobar que inicia; la validación funcional debe hacerse desde Hermes, verificando que las herramientas aparecen, que las consultas devuelven datos reales y que las operaciones de cambio respetan la confirmación y la verificación posterior.
