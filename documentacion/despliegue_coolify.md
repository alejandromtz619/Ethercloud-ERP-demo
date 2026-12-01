# Despliegue de una instancia en Coolify

Una instancia por cliente: su propio PostgreSQL, su backend y su frontend, como **tres recursos separados** en
Coolify, detrás de **un solo dominio**. La misma imagen sirve para todos los clientes; lo que cambia son las
variables de entorno (infraestructura, las carga Ether) y lo que el cliente configura desde la web.

Ejemplo usado en toda la guía: DINÁMICA STORE, dominio `dinamica.ethercloud.co`, rama `release/dinamica`.

```
                 https://dinamica.ethercloud.co   (Traefik de Coolify, certificado Let's Encrypt)
                   │                              │
            /api/* │                              │ /*
                   ▼                              ▼
     ┌──────────────────────────┐   ┌──────────────────────────┐
     │ backend  (FastAPI)       │   │ frontend (React estático)│
     │ /backend/dockerfile :8000│   │ /frontend/dockerfile :3000│
     │ volumen  /app/uploads    │   └──────────────────────────┘
     └────────────┬─────────────┘
                  │ red interna de Coolify (sin puerto público)
                  ▼
     ┌──────────────────────────┐
     │ PostgreSQL 16            │── backup diario en el disco del servidor
     └──────────────────────────┘
```

---

## 1. Servidor

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Ubuntu 22.04 / 24.04 | Ubuntu 24.04 |
| CPU / RAM | 2 vCPU / 4 GB | 4 vCPU / 8 GB |
| Disco | 40 GB SSD | 80 GB SSD (backups locales) |

- El build del frontend necesita unos 3 GB de memoria. Con 4 GB, crear **swap de 2 GB** antes del primer deploy:
  ```bash
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  ```
- Firewall: abiertos sólo **22, 80 y 443**. PostgreSQL nunca se publica.
- **Agregar el servidor al Coolify existente** (no hace falta instalar otro Coolify): *Servers › Add* → IP, usuario
  `root` y la llave SSH de Coolify (*Keys & Tokens*). *Validate & Install* instala Docker. Así todos los clientes
  se manejan desde el mismo panel y no hace falta un dominio para otro panel.

## 2. DNS

Un único registro:

| Tipo | Nombre | Valor |
|---|---|---|
| A | `dinamica.ethercloud.co` | IP pública del servidor |

No hace falta un subdominio para la API (va en `/api` del mismo dominio) ni para la base (no se publica).
Esperar a que resuelva (`nslookup dinamica.ethercloud.co`) antes del primer deploy: si no, Let's Encrypt falla y
queda un certificado autofirmado hasta el próximo intento.

## 3. Proyecto

*Projects › New*: `Dinámica Store`, environment `production`. Los tres recursos van ahí y en el servidor nuevo.

## 4. PostgreSQL

1. *New resource › Databases › PostgreSQL*. Imagen `postgres:16-alpine`.
2. *General*: nombre `dinamica-db`; usuario `ethercloud`; base `ethercloud_erp`; la contraseña que genera Coolify.
3. **No** marcar *Make it publicly available*.
4. *Start*. Copiar la **Postgres URL (internal)** (`postgres://ethercloud:…@<id>:5432/ethercloud_erp`): es la
   `DATABASE_URL` del backend. El backend acepta `postgres://` y `postgresql://`.
5. *Backups › Add scheduled backup*:
   - Frecuencia `0 3 * * *` (03:00 todos los días; la zona del servidor es UTC, o sea 23:00/00:00 en Paraguay).
   - Bases: `ethercloud_erp`.
   - Retención local: 14 copias. **Sin S3.**
   - Las copias quedan en el disco del servidor, en `/data/coolify/backups/databases/…`.

## 5. Backend

1. *New resource › Private repository (GitHub App)* → repo `Ethercloud-ERP-demo`, rama **`release/dinamica`**.
2. *Build pack*: **Dockerfile**. *Base directory*: **`/backend`**. *Dockerfile location*: **`/dockerfile`**
   (en minúsculas, como está en el repo).
3. *Ports exposes*: `8000`.
4. *Domains*: **`https://dinamica.ethercloud.co/api`**.
5. *Advanced*: **desmarcar *Strip Prefixes***. El backend espera las rutas con `/api` adelante; si Coolify lo
   quita, todo responde 404.
6. *Environment variables* (marcar como *secret* las tres claves):

   | Variable | Valor |
   |---|---|
   | `DATABASE_URL` | la URL interna del paso 4 |
   | `JWT_SECRET` | `openssl rand -hex 32`. **Obligatoria**: sin ella el backend no arranca |
   | `CLAVE_CIFRADO` | `openssl rand -hex 32`. **No cambiarla nunca**: cifra las API keys guardadas desde la web |
   | `CODIGO_ALTA` | `openssl rand -hex 12`. Se borra después del alta (paso 7) |
   | `MODULOS` | `compras,seriales,recibos,remisiones,importar,turismo` (+ `fe` cuando tenga factura electrónica) |
   | `MODULOS_OCULTOS` | `laboratorio,delivery` |
   | `WEB_CONCURRENCY` | `2` (~150 MB por proceso) |

   No hacen falta: `CORS_ORIGINS` (mismo dominio), `BACKEND_URL`, `REACT_APP_*`.
   Guardar `JWT_SECRET` y `CLAVE_CIFRADO` también en el gestor de contraseñas de Ether: si se pierde el servidor,
   `CLAVE_CIFRADO` hace falta para leer las claves de la base restaurada.
7. *Persistent storage › Add › Volume*: nombre `dinamica-uploads`, destino **`/app/uploads`** (imágenes de
   productos, logo, PDF de enlaces). Sin esto se pierden en cada deploy.
8. *Healthcheck*: habilitado, path **`/api/health`**, puerto `8000`. Con el healthcheck, Coolify no saca el
   contenedor viejo hasta que el nuevo responde, así que una migración que falla no deja al cliente sin sistema.
9. *Deploy*. En los logs tiene que aparecer el arranque de uvicorn y, en una base vacía,
   `Instancia sin usuarios…` no debe aparecer si `CODIGO_ALTA` está cargado.
   Prueba: `https://dinamica.ethercloud.co/api/health` → `{"status":"healthy",…}`.

## 6. Frontend

1. *New resource* → mismo repo y misma rama `release/dinamica`.
2. *Build pack*: Dockerfile. *Base directory*: **`/frontend`**. *Dockerfile location*: **`/dockerfile`**.
3. *Ports exposes*: `3000`.
4. *Domains*: **`https://dinamica.ethercloud.co`**.
5. Sin variables de entorno: la web llama a `/api` en su mismo dominio.
6. *Healthcheck*: path `/`, puerto `3000`.
7. *Deploy* (el primer build tarda 5–10 minutos).

Traefik da prioridad a la regla más específica: `/api` va al backend aunque el frontend tenga el dominio entero.

## 7. Alta de la instancia

1. Abrir `https://dinamica.ethercloud.co`. Con la base vacía aparece **Configuración inicial** (`/alta`).
2. Cargar el `CODIGO_ALTA`, los datos de la empresa (RUC con su dígito verificador) y el primer administrador con
   **su propia contraseña** (la elige el cliente o se le entrega por un canal seguro).
3. Entra solo. El alta funciona una sola vez: después responde 404.
4. En Coolify, **borrar `CODIGO_ALTA`** del backend y *Restart*.
5. *Sistema › Configuración*:
   - **Empresa:** logo (URL de la imagen) y datos.
   - **Marca y nombres:** colores de la empresa (principal y menú, en #RRGGBB) y cómo se llama la categoría de un
     producto. DINÁMICA: `#ED1C24`, `#1D1C63`, Sector / Sectores, masculino.
   - **Documentos impresos:** ciudad y ajustes de la factura preimpresa, y **renglones por venta** (tope de
     productos distintos en una venta para que entren en el papel; 0 = sin tope). DINÁMICA: los renglones de su
     factura preimpresa.
   - **Timbrado y numeración:** número de timbrado, vigencia, establecimiento y punto del talonario. Debajo, en
     *Numeración de documentos*, el **último número usado** de cada documento: el de la última nota de pedido y la
     última factura del sistema anterior (o la hoja anterior a la primera del talonario que se va a usar), y el
     último N.º de cliente (los clientes importados conservan su número; los nuevos siguen desde ahí). El
     sistema sigue desde ahí y no deja cargar un número menor a uno ya emitido. Sin timbrado, la factura
     preimpresa se imprime como antes, sin numeración. El dashboard avisa 60 días antes de que venza el timbrado.
     Con el módulo `compras` aparece también el N.º interno de compra (arranca en 1).
   - **Seriales y garantía** (módulo `seriales`): meses de garantía desde la venta (12 por defecto; 0 = sin
     garantía). La búsqueda de seriales muestra si cada unidad vendida sigue en garantía.
6. *Permisos*: los permisos de los módulos (`compras.ver`, `compras.crear`...) los tiene el administrador desde el
   primer arranque; a los demás roles se les asignan acá (por ejemplo, `compras.ver` y `compras.crear` a quien
   recibe la mercadería, `seriales.ver` a quien atiende garantías). La venta no necesita un permiso aparte para
   elegir seriales: alcanza con `ventas.crear`. Cobranzas: `recibos.ver` y `recibos.crear` a quien cobra,
   `recibos.anular` sólo a quien puede deshacer un cobro. Notas de crédito: `notas_credito.ver` y
   `notas_credito.crear`. Con timbrado, las NC se numeran con su talonario (Configuración › Numeración: cargar
   el último N.º de NC usado); sin timbrado, con un número interno. Remisiones: `remisiones.ver` y
   `remisiones.crear` (también numeradas con su talonario si hay timbrado). Libro de ventas: `libro_ventas.ver`
   al contador (o `reportes.ver`).
7. *Importar Excel* (módulo `importar`, permiso `importar.usar`): cargar en este orden **productos** (con su
   stock: "Reemplazar por el del Excel"), **clientes** y **saldos de clientes** (lo que deben hoy, una fila por
   factura). Cada importación lee la planilla tal como está, propone las columnas y corre primero un
   **simulacro** que no graba nada; recién después se importa (todo junto: si algo falla no queda a medias).
   Las filas con error se corrigen en el Excel y se vuelve a subir: lo ya importado se actualiza, no se duplica.
   Excel viejo (.xls): guardarlo antes como .xlsx.
8. *Stock*: un almacén llamado **Tienda** (o el que corresponda). Las compras entran ahí por defecto; si hay más de
   uno, la pantalla de compra deja elegir.

## 8. Actualizar

El código se desarrolla en ramas y se une a `main`. Cada cliente sigue **su rama de release**, que Ether adelanta
a mano cuando algo está probado. Un push a `main` no le cambia nada a un cliente.

```bash
# adelantar la instancia de DINÁMICA a lo que hay en la rama probada (sólo fast-forward)
git fetch origin
git push origin origin/fase4/comercio:release/dinamica      # o origin/main:release/dinamica
```

- Con *Auto Deploy* (webhook de la GitHub App) el push dispara el deploy. Si no, *Redeploy* en cada recurso.
- **Primero el backend, después el frontend**: el backend aplica solo las migraciones de `backend/migraciones/` al
  arrancar. Si una falla, el contenedor nuevo no pasa el healthcheck y sigue andando el anterior; el error queda en
  los logs del deploy.
- Antes de una actualización con migraciones: backup manual (*Backups › Backup now*).
- Volver atrás: *Deployments* → el deploy anterior → *Rollback*. Ojo: si el deploy nuevo ya aplicó una migración,
  el código viejo corre sobre el esquema nuevo. Las migraciones del repo sólo agregan (columnas con valor por
  defecto, tablas), así que el código anterior sigue funcionando.

## 9. Backups y restauración

Todo queda en el disco del servidor:

| Qué | Dónde | Cómo |
|---|---|---|
| Base de datos | `/data/coolify/backups/databases/…` | Backup programado de Coolify (paso 4), 14 copias |
| Archivos subidos | volumen `dinamica-uploads` (`docker volume inspect` muestra la ruta, en `/var/lib/docker/volumes/…`) | Persiste entre deploys |

Si se pierde el servidor se pierden también estas copias. Por eso, **una vez por semana, bajar una copia** a una
PC de Ether:
```bash
scp -r root@<ip>:/data/coolify/backups/databases ./backups-dinamica/
ssh root@<ip> 'tar czf - -C /var/lib/docker/volumes <volumen>/_data' > uploads-dinamica-$(date +%F).tgz
```

**Backup manual** (desde el servidor):
```bash
docker ps --format '{{.Names}}' | grep -i postgres            # nombre del contenedor de la base
docker exec <contenedor> pg_dump -U ethercloud -Fc ethercloud_erp > dinamica-$(date +%F).dump
```

**Restaurar** (con el backend detenido, *Stop* en Coolify):
```bash
docker exec -i <contenedor> pg_restore -U ethercloud -d ethercloud_erp --clean --if-exists --no-owner < dinamica-AAAA-MM-DD.dump
```
Después, *Start* del backend. Las copias de Coolify son de `pg_dump` en formato *custom*: se restauran igual. Si
se restaura en un servidor nuevo, el backend necesita la **misma `CLAVE_CIFRADO`** para leer las API keys.

Probar una restauración en una base de prueba **antes** de la puesta en marcha, y después cada tanto.

## 10. Checklist de alta

- [ ] Servidor agregado a Coolify, swap creada, firewall 22/80/443
- [ ] Registro A resolviendo
- [ ] PostgreSQL sin puerto público, backup diario configurado y probado (*Backup now*)
- [ ] Backend: rama de release, `/backend`, `/dockerfile`, dominio `/api`, **Strip Prefixes desmarcado**, variables,
      volumen `/app/uploads`, healthcheck `/api/health`
- [ ] Frontend: rama de release, `/frontend`, `/dockerfile`, dominio raíz, healthcheck `/`
- [ ] `https://…/api/health` responde y el certificado es de Let's Encrypt
- [ ] `/alta` hecho, `CODIGO_ALTA` borrado
- [ ] Configuración cargada (logo, marca, documentos y renglones por venta, timbrado y últimos números de nota,
      factura y cliente)
- [ ] Permisos de compras asignados a los roles que los usan; almacén "Tienda" creado
- [ ] Importados productos, clientes y saldos (simulacro sin errores pendientes); el total de saldos coincide
      con el del Excel
- [ ] Productos con serial marcados ("Controla número de serie") y, si ya tenían stock, sus seriales cargados en
      *Seriales › Seriales del stock existente* (la tarjeta "Unidades sin serial" tiene que quedar en 0: si no,
      esas unidades no se pueden vender)
- [ ] Una imagen de producto subida se ve (comprueba el volumen y `/api/uploads`)
- [ ] `JWT_SECRET` y `CLAVE_CIFRADO` guardadas en el gestor de contraseñas de Ether
- [ ] Restauración de backup probada

## 11. Problemas frecuentes

| Síntoma | Causa | Arreglo |
|---|---|---|
| Todo lo de `/api` da 404 | Coolify le quita el prefijo | Backend › Advanced › desmarcar *Strip Prefixes* y redeploy |
| El login da error de red o devuelve HTML | El dominio del backend no tiene `/api`, o el backend no está arriba | Revisar *Domains* del backend y sus logs |
| El backend no arranca: `JWT_SECRET no está configurado` | Falta la variable | Cargarla (32+ caracteres) |
| `Falló la migración …` | Una migración no se pudo aplicar | Sigue el contenedor anterior. Leer el error, corregir con una migración nueva |
| No se ven las imágenes de productos | Falta el volumen, o el frontend es anterior a `/api/uploads` | Volumen en `/app/uploads`; redeploy del frontend |
| El build del frontend se corta (`Killed`, `JavaScript heap out of memory`) | Falta memoria | Swap de 2 GB (sección 1) |
| Certificado autofirmado | El DNS no resolvía en el primer deploy | Con el DNS ya bien, *Restart* del proxy en *Servers › Proxy* |
| `/alta` dice que no hay código | Falta `CODIGO_ALTA` (12+ caracteres) | Cargarlo y *Restart* |

## 12. Probar la instancia en local

`docker-compose.yml` arma lo mismo con un proxy Caddy que hace de Traefik:
```bash
cp .env.example .env          # completar DB_PASSWORD, JWT_SECRET, CLAVE_CIFRADO, CODIGO_ALTA
docker compose up -d --build
# http://localhost:8080  ->  /alta
docker compose logs -f backend
docker compose down           # -v borra también la base y los archivos
```
