# Conectar Search Chamba con asistentes

El servidor `search_chamba` es independiente del panel. Puede leer SQLite aunque Next.js y FastAPI estén apagados.
Usa una base ya inicializada. No ejecuta migraciones, sincronizaciones ni postulaciones.

## Comprobación local en Windows

Desde la raíz del repositorio, con Python 3.12 o superior y el entorno virtual del proyecto:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
.\.venv\Scripts\python.exe -m scripts.mcp_client check
```

El resultado debe incluir las diez herramientas y `MCP OK`. El comando abre un proceso stdio temporal,
consulta una vacante sin imprimir su contenido y termina. No necesita credenciales externas.
El servidor usa la ruta `DATABASE_PATH` del proyecto. La muestra ampliada y el historial de calibración
se leen junto a esa base. Los identificadores de vacantes solo tienen sentido dentro de la misma base.

## Inicio de sesión en Windows

Desde PowerShell en la raíz del proyecto, después de instalar el cliente oficial en la ruta indicada abajo:

~~~powershell
.\scripts\tunnel_credentials.ps1
.\scripts\tunnel_startup.ps1 Enable
.\scripts\tunnel_startup.ps1 Start
.\scripts\check_tunnel.ps1
~~~

La primera orden pide el ID y la clave de ejecución y ejecuta el diagnóstico del cliente.
Windows PowerShell guarda el ID y una contraseña cifrada mediante [DPAPI](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/export-clixml)
en %LOCALAPPDATA%\SearchChamba\tunnel.xml. El ID no se cifra. La clave se descifra para el proceso
del túnel. Otros programas que se ejecuten como tu usuario pueden descifrarla. Mantén el repositorio
y el cliente bajo tu control. No compartas el archivo. Para rotar la clave usa Stop, ejecuta `.\scripts\tunnel_credentials.ps1 -ReuseTunnel`,
usa Start y revoca la anterior en Platform. Si quedó expuesta, revócala inmediatamente.
Introduce el secreto completo únicamente en el campo oculto de PowerShell.

Enable crea Search Chamba MCP.lnk en la carpeta Inicio del usuario actual. La sesión debe estar abierta.
Un HTTP 200 local solo indica que el cliente responde. Si todos los ciclos fallan, comprueba la clave completa y los permisos antes de reintentar.
El lanzador reintenta el diagnóstico hasta doce veces mientras se conecta la red. Si mueves la carpeta,
vuelve a ejecutar Enable. Status indica si existen el acceso directo y la credencial. Comprueba la
conexión con check_tunnel.ps1 una vez completado el arranque. Para desactivar y retirar la configuración:

~~~powershell
.\scripts\tunnel_startup.ps1 Disable
.\scripts\tunnel_startup.ps1 Stop
.\scripts\tunnel_credentials.ps1 -Remove
~~~

Stop detiene los clientes de este proyecto en la sesión actual. Eliminar el archivo no revoca la clave.

## ChatGPT con Secure MCP Tunnel

Esta vía utiliza el proceso stdio local. Requiere acceso a túneles en la cuenta de OpenAI y en el
espacio de ChatGPT de destino. Restringe su uso a tu cuenta personal. Cualquier persona con acceso
al túnel podría consultar tus datos, ya que Search Chamba es monousuario.

1. En [Túneles de Platform](https://platform.openai.com/settings/organization/tunnels) comprueba
   que el túnel está vinculado al espacio de ChatGPT correcto. Copia el ID que comienza con `tunnel_`.
2. En este equipo se instaló el [cliente oficial](https://github.com/openai/tunnel-client/releases/latest)
   en `.venv\chamba-tunnel\tunnel-client.exe`. Si vuelves a crear el entorno, reinstálalo allí o en el PATH.
3. Desde PowerShell, en la raíz del proyecto, inicia una sesión interactiva.

```powershell
.\scripts\link_chatgpt.ps1
```

4. Introduce el ID y, en el campo oculto, una [clave de ejecución](https://platform.openai.com/settings/organization/api-keys)
   con los permisos Tunnels Read + Use. No uses claves de administrador. Si CONTROL_PLANE_API_KEY ya
   existe en el entorno, se usa esa clave. El script no guarda la clave en archivos ni la pasa en argumentos.
5. Deja abierta la ventana mientras uses ChatGPT. Comprueba con `.\scripts\check_tunnel.ps1` que
   el túnel esté listo. Ctrl+C detiene el proceso. El túnel puede estar listo antes de crear el plugin.
6. En [Plugins de ChatGPT](https://chatgpt.com/plugins) agrega un servidor MCP personalizado, elige
   **Tunnel** y selecciona el túnel de Search Chamba. Para un túnel privado de uso personal, el servidor
   stdio no necesita autenticación adicional. Revisa el aviso, crea el plugin sin compartirlo y verifica
   las 13 herramientas. Si ya existe, pulsa **Refresh** y abre una conversación nueva.
7. En un chat nuevo habilita el plugin y pide «Usa Search Chamba y llama a get_application_stats con
   days=180. Devuelve los campos recent y overall.total». Comprueba que ChatGPT muestre la llamada.
   Consulta la [guía de conexión](https://developers.openai.com/apps-sdk/deploy/connect-chatgpt) y
   la [guía de túneles](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).

El túnel y la API de OpenAI son conexiones diferentes. El cliente local opcional de Responses API requiere
`OPENAI_API_KEY` y un modelo con herramientas. No registra un plugin en ChatGPT.

```powershell
.\.venv\Scripts\python.exe -m scripts.mcp_client openai --model $env:OPENAI_MODEL --prompt "Compara mis fuentes de empleo"
```

## Gemini con cuenta personal en Windows

Usa [Google Antigravity CLI](https://antigravity.google/docs/cli/mcp/). Google [retiró el acceso
personal a Gemini CLI](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).
La configuración de este proyecto está en [.agents/mcp_config.json](.agents/mcp_config.json) y utiliza
el Python de `.venv`. No modifica la configuración global de Google.

1. Abre PowerShell en la raíz de Search Chamba.
2. Si aún no hay sesión de Google, ejecuta `agy login` y termina la autorización en Google.
3. Ejecuta `agy`. Si confías en este proyecto, autoriza únicamente esta carpeta.
4. Usa `/mcp` en la sesión y comprueba que aparezca `search_chamba`.
5. Pide «Usa únicamente get_application_stats de search_chamba para resumir mis postulaciones
   de los últimos 180 días». Aprueba esa consulta si se solicita.

El archivo [.gemini/settings.json](.gemini/settings.json) sigue disponible para cuentas compatibles
con Gemini CLI. Ver el servidor en una lista de herramientas no demuestra que el modelo pueda responder.
La integración verificada usa Antigravity CLI, no la aplicación web de Gemini.

## Gemini API sin publicar un puerto

El cliente Python usa el SDK de Google para solicitar funciones y ejecuta sus llamadas mediante una
sesión MCP local. Configura `GEMINI_API_KEY` y `GEMINI_MODEL` en el entorno del proceso con valores válidos.

```powershell
.\.venv\Scripts\python.exe -m scripts.mcp_client gemini --model $env:GEMINI_MODEL --prompt "¿Qué habilidades me faltan?"
```

Ambos clientes de modelos admiten un máximo de cinco llamadas a herramientas por consulta.
El proveedor recibe la pregunta, las definiciones de herramientas y sus resultados. Puede cobrar por uso.

## Streamable HTTP opcional

```powershell
$env:CHAMBA_MCP_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m backend.mcp_server --transport http --port 8765
```

El servidor escucha exclusivamente en `http://127.0.0.1:8765/mcp`. Requiere el encabezado
`Authorization: Bearer <token>`. No admite credenciales en la URL, orígenes web arbitrarios ni una
API de escritura. Para rotar el secreto, detén el proceso y genera uno nuevo. No uses el token estático
como autenticación pública de ChatGPT. Una implementación pública de ChatGPT con autorización
requiere [OAuth para MCP](https://developers.openai.com/apps-sdk/build/auth).

Si ya dispones de una pasarela HTTPS privada, puedes publicar únicamente la ruta MCP para un cliente
autorizado. Configura `CHAMBA_MCP_HOST` con el nombre del host exacto si la pasarela conserva el host externo.
Evita reenviar la aplicación FastAPI, el dashboard, el directorio data o el puerto de desarrollo.
Para [Gemini Interactions API](https://ai.google.dev/gemini-api/docs/function-calling) el objeto de
herramienta remota se construye del lado del servidor, con los secretos en memoria:

```python
import os
tool = {
    "type": "mcp_server",
    "name": "search_chamba",
    "url": os.environ["CHAMBA_MCP_HTTPS_URL"],
    "headers": {"Authorization": "Bearer " + os.environ["CHAMBA_MCP_TOKEN"]},
}
```

El cliente de Python local es suficiente si no tienes un endpoint HTTPS. Este proyecto no despliega una
pasarela ni comparte claves con terceros de forma automática.

## Cambios con confirmación

El túnel de link_chatgpt.ps1 y las configuraciones locales de Antigravity y Gemini CLI usan
`--writes` en Windows. Stdio sin ese argumento y el transporte HTTP conservan diez consultas.
Para cada cambio revisa ID, empresa, puesto y acción en el diálogo de Windows. Solo **Sí** autoriza.
Cerrar, rechazar o esperar 60 segundos cancela el cambio. Si el cliente pierde la conexión,
consulta el estado antes de reintentar. No se envían solicitudes a empleadores ni se crean citas externas.

Los favoritos se guardan en la tabla local mcp_saved_jobs, creada al aprobar el primero.
Usa search_jobs con saved_only=true y status=all para consultar los favoritos visibles desde MCP.
En el panel abre **Favoritos** para ver los mismos registros, aplicar filtros o pulsar **Actualizar**.
La vista también se actualiza al volver a la ventana. En el detalle, **Guardar en favoritos** y
**Quitar de favoritos** solo cambian el marcador. La etapa y las notas se conservan. Para seguimiento consulta get_job_details y pasa
application_revision como revision. Los cambios de etapa se añaden al historial del panel.
La nota opcional admite 250 caracteres en una línea. Una candidatura cerrada no se reabre por MCP.
Las entrevistas usan screen, technical o final. Las demás etapas son submitted, silent, reply,
positive, offer, hired, rejected y withdrawn. Las tres últimas cierran la candidatura y su pendiente.

## Herramientas

| Herramienta | Ejemplo de argumentos | Alcance |
|---|---|---|
| save_job | {"job_id":12} | Guardar favorito local |
| update_application | {"job_id":12,"stage":"reply","revision":0} | Registrar un cambio en una candidatura enviada |
| record_interview | {"job_id":12,"stage":"technical","revision":1} | Añadir una entrevista al historial |
| search_jobs | `{"query":"Python","minimum_score":60,"last_hours":48,"limit":5}` | Puesto y empresa, orden por afinidad, paginación con next_offset |
| get_job_details | `{"job_id":12}` | Metadatos y hasta veinte requisitos, sin texto completo del anuncio |
| get_daily_priorities | `{"limit":5}` | Orden base, sin ajustes de estrategia o historial de la interfaz |
| explain_match | `{"job_id":12}` | Componentes disponibles, cobertura y posibles impedimentos |
| compare_jobs | `{"job_ids":[12,14]}` | Dos a cinco IDs diferentes |
| get_skill_gaps | `{"minimum_score":60}` | Brechas verificables de puestos activos compatibles |
| get_application_stats | `{"days":180}` | Resultados maduros y recuentos recientes |
| get_source_performance | `{}` | Conversión y coste por portal |
| find_duplicates | `{"limit":10}` | Candidatos a revisión, sin fusionar registros |
| get_calibration_report | `{"dataset":"field"}` | Etiquetas humanas agregadas, con technical, field o validation |

Los IDs son ilustrativos. Primero usa search_jobs. El servidor no expone consultas SQL arbitrarias,
documentos, notas, borradores, correo, credenciales ni el perfil completo. Los resultados incluyen
metadatos de vacantes, señales de afinidad y estadísticas potencialmente privadas. Los textos procedentes
de ofertas se tratan como datos externos y la redacción automática no garantiza anonimato absoluto.

## Pruebas reproducibles

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_mcp*.py" -v
```

Las pruebas usan SQLite temporal, stdio real, HTTP local y los SDK oficiales con respuestas HTTP simuladas.
No verifican una sesión autenticada en un proveedor real.
