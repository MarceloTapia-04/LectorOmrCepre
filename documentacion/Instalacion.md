# Instalación, configuración y actualización

Esta guía se dirige al responsable de TI. La prueba se hizo en Windows 11 con MySQL 8 local. El equipo definitivo, su red, sus permisos y el espacio disponible deben verificarse en CEPRE.

## Preparar el servidor

1. Reserve espacio para dos imágenes JPEG por hoja, registros, temporales y respaldos. Mida el crecimiento con un lote representativo y proyecte la cantidad de simulacros que se conservarán. Registre espacio libre inicial y final. No extrapole solo desde el tamaño del PDF.
2. Use MySQL 8.0.16 o posterior de la serie 8, con InnoDB y el cliente y las utilidades de respaldo. En Windows se probó 8.0.46. Mantenga MySQL en el equipo de la aplicación. Las estaciones solo necesitan un navegador actualizado, acceso a la dirección autorizada y un lector de XLSX.
3. Para instalar desde el código, abra PowerShell en la carpeta del proyecto y prepare un entorno independiente. El ejecutable ya empaquetado incluye el intérprete y sus bibliotecas. Para preparar el primer administrador use un entorno con el código de la misma versión.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import cv2, pymupdf, pymysql; print(cv2.__version__)"
```

4. Siga el [orden de instalación de MySQL](../database/README.md#instalación-nueva) en una base nueva. Cree la cuenta local de servicio en Workbench antes de aplicar los permisos. No ejecute el esquema inicial sobre datos existentes.
5. Configure la contraseña de servicio a través de `OMR_DB_PASSWORD` en el proceso o en `%LOCALAPPDATA%\LectorOMR\mysql.password` en UTF-8 sin BOM, con acceso limitado a la identidad que inicia el servidor. La variable tiene prioridad. El usuario predeterminado es `lectoromr_app` y puede indicarse con `OMR_DB_USER`. Verifique la conexión antes de habilitar usuarios.

| Parámetro | Valor predeterminado | Uso |
| --- | --- | --- |
| OMR_DB_PORT | 3306 | Puerto del MySQL local en 127.0.0.1. |
| OMR_DB_NAME | LectorOMRDemo | Esquema ya creado y con permisos. Los scripts SQL de instalación usan el nombre predeterminado. |
| OMR_HOST y OMR_PORT | 0.0.0.0 y 8000 | Dirección y puerto del ejecutable. Para pruebas individuales use 127.0.0.1. |
| OMR_NO_BROWSER | Sin definir | Con 1 se omite la apertura automática del navegador. |

## Crear el primer administrador

Solo para una instalación nueva. Con el entorno de Python anterior, guarde el siguiente ejemplo en un archivo temporal fuera del repositorio y ejecútelo desde la raíz con el intérprete del entorno y el proyecto en la ruta de importación. También puede pegarlo en la consola interactiva de Python abierta en esa carpeta. Use una cuenta de provisión autorizada para insertar en Usuario. La cuenta de servicio tiene permisos limitados.

```python
from getpass import getpass
import pymysql
from app.auth import password_hash

db = pymysql.connect(host="127.0.0.1", user=input("Usuario de provisión MySQL: "),
                     password=getpass("Clave MySQL: "), database="LectorOMRDemo")
clave = getpass("Nueva contraseña de administración: ")
if not clave or len(clave) > 256 or clave != getpass("Repita la contraseña: "):
    db.close()
    raise ValueError("Contraseña vacía, demasiado larga o distinta.")

with db, db.cursor() as cur:
    cur.execute("INSERT INTO Usuario (Dni,NombreCompleto,ContrasenaHash,Rol) "
                "VALUES (%s,%s,%s,%s)",
                ("00000000", "Administración CEPRE", password_hash(clave), "Administrador"))
    db.commit()
```

Cierre el intérprete. El identificador de acceso reservado es `admin`. No repita la inserción si ya existe. Registre las cuentas docentes con su DNI desde **Docentes** y distribuya sus credenciales por el canal institucional.

## Arranque y aceptación de la instalación

En Windows, inicie una sola instancia. Para la prueba individual del ejecutable use la siguiente configuración.

```powershell
$env:OMR_HOST = "127.0.0.1"
$env:OMR_PORT = "8000"
.\dist\LectorOMR.exe
```

Con el código use `.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. La aplicación conserva las sesiones en memoria. Use un solo proceso y evite la recarga automática durante el servicio. Para reconstruir el ejecutable desde el entorno preparado instale PyInstaller 6.22.3 y ejecute `python -m PyInstaller LectorOMR.spec` con ese entorno activo.

1. Abra `http://127.0.0.1:8000`. Inicie sesión y consulte el padrón y el catálogo. Ver la pantalla de ingreso por sí sola no comprueba MySQL. Ante un fallo revise servicio, puerto, base, identidad de Windows y permisos de la cuenta.
2. Para la red institucional, coordine con TI la publicación mediante HTTPS y el acceso solo desde estaciones autorizadas. El ejecutable arranca por defecto sobre todas las interfaces con HTTP. Puede mantenerlo en 127.0.0.1 detrás de un intermediario HTTPS en el servidor. Restrinja el acceso directo al puerto interno. No abra MySQL a las estaciones.
3. Desde cada estación pruebe la dirección institucional con ambos roles, carga, consulta y descarga. Registre fecha, versión, equipo, navegador e incidencia en la [lista de entrega](Entrega.md). Si el acceso local funciona y el remoto falla, revise dirección, reglas de red y límites de tamaño y tiempo de la pasarela.
4. En un entorno de práctica separado ejecute la [demostración](demostracion/Guia.md), reinicie la aplicación y recupere el lote tras iniciar sesión otra vez. Verifique ambas imágenes, la clave y los dos Excel. Antes del uso real confirme el padrón y las asignaciones con CEPRE.

## Actualizar y volver atrás

1. Registre la revisión Git, las versiones de dependencias, la huella del ejecutable y la configuración en un inventario restringido. Conserve la carpeta anterior y el ejecutable anterior. Coordine una pausa sin cargas ni ediciones pendientes.
2. Detenga la aplicación, haga una [copia y restauración de ensayo](../database/README.md#copia-y-restauración) y confirme su integridad. Esta entrega no requiere cambios de esquema respecto de la versión con áreas de admisión.
3. Instale en otra carpeta, valide contra la copia y repita el recorrido de aceptación. Cambie al nuevo arranque en la ventana autorizada. Verifique cuentas, un lote previo y exportación antes de reanudar las escrituras.
4. Si falla, suspenda el acceso, conserve el registro del error y vuelva a la carpeta y configuración previas. Con el mismo esquema conserve los datos vigentes. Si hubiera daños, preserve el estado actual y compare la copia restaurada en aislamiento. Concilie las operaciones posteriores con el responsable antes de sustituir datos. Repita las verificaciones y documente la decisión.
