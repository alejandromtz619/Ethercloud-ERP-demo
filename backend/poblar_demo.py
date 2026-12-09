"""
Datos de prueba para la DEMO del ERP (demo-erp.ethercloud.co): una pinturería y ferretería FICTICIA con
varios meses de historia, para que todas las pantallas se vean con movimiento (dashboard, B.I., reportes,
historial, stock, créditos, delivery, flota, sueldos, gastos, presupuestos, facturas agrupadas, laboratorio).

Corre solo al arrancar la API cuando CORS_ORIGINS es únicamente https://demo-erp.ethercloud.co (en segundo
plano, un solo proceso, una sola vez). Los usuarios nuevos quedan con contraseña aleatoria que no se muestra:
se cambia en Usuarios. A mano (muestra las contraseñas):

    python poblar_demo.py --confirmar-demo                  (en la terminal del backend, en Coolify)
    opcionales: --empresa-id N  (por defecto, la primera)  --meses 6  --semilla 2026  --otra-vez

Las ventas, la confirmación, el stock (FIFO y costo), los créditos y las facturas agrupadas pasan por las
mismas funciones que usa la API (armar_venta, confirmar_venta, crear_factura_grupal...): los números cuadran
como si se hubiera cargado todo a mano. Después se les pone la fecha que corresponde en la historia.

Nunca en la instancia de un cliente: agrega clientes, productos, usuarios y movimientos inventados. Deja la
marca demo.poblada en ajustes_sistema y no vuelve a correr salvo con --otra-vez. No toca la facturación
electrónica: las facturas electrónicas de prueba se emiten desde la pantalla (SIFEN SIS en SANDBOX).
"""
import argparse
import asyncio
import random
import secrets
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

PY = ZoneInfo("America/Asuncion")
MARCA = "demo.poblada"

# ------------------------------------------------------------------ catálogo ficticio
CATEGORIAS = ["Pinturas látex", "Esmaltes sintéticos", "Barnices y protectores", "Impermeabilizantes",
              "Rodillos y pinceles", "Herramientas", "Lijas y abrasivos", "Solventes", "Accesorios de pintura",
              "Aerosoles", "Ferretería y seguridad"]
MARCAS = ["Colorplus", "Kolortex", "Brillomax", "Guaraní Química", "ProPincel", "Fortex", "Abrasol", "Tecnofix"]
PROVEEDORES = [  # nombre, RUC sin DV, dirección, teléfono, email, marcas que trae
    ("Distribuidora Colorplus S.A.", "80047125", "Avda. Eusebio Ayala km 4,5, Asunción", "021 550 120",
     "ventas@colorplus.com.py", ["Colorplus", "Kolortex"]),
    ("Química Guaraní S.R.L.", "80063318", "Ruta 2 km 18, Capiatá", "0228 633 400", "pedidos@quimicaguarani.com.py",
     ["Guaraní Química", "Brillomax"]),
    ("Herramientas del Sur S.A.", "80081207", "Avda. Mcal. López 3420, Asunción", "021 612 870",
     "comercial@herrasur.com.py", ["Fortex", "Tecnofix"]),
    ("Abrasivos Paraguay S.R.L.", "80092546", "Calle Tte. Ettiene 455, Fernando de la Mora", "021 503 991",
     "info@abrasivospy.com.py", ["Abrasol"]),
    ("Pinceles y Rodillos ProPincel", "80105733", "Avda. Defensores del Chaco 1650, San Lorenzo", "021 585 300",
     "ventas@propincel.com.py", ["ProPincel"]),
    ("Importadora Tres Fronteras S.A.", "80117024", "Avda. San Blas 1200, Ciudad del Este", "061 512 700",
     "importaciones@tresfronteras.com.py", ["Tecnofix", "Fortex"]),
]
# (categoría, marca, nombre, costo, precio, IVA, popularidad 1-10, stock mínimo)
PRODUCTOS = [
    ("Pinturas látex", "Colorplus", "Látex interior mate Blanco 4 L", 92000, 135000, 10, 10, 12),
    ("Pinturas látex", "Colorplus", "Látex interior mate Blanco 18 L", 330000, 465000, 10, 9, 8),
    ("Pinturas látex", "Colorplus", "Látex exterior acrílico Blanco 18 L", 420000, 595000, 10, 7, 6),
    ("Pinturas látex", "Colorplus", "Látex exterior acrílico Marfil 4 L", 118000, 168000, 10, 6, 8),
    ("Pinturas látex", "Kolortex", "Látex lavable satinado Blanco 4 L", 125000, 179000, 10, 6, 6),
    ("Pinturas látex", "Kolortex", "Látex para cielorraso antihongo 18 L", 285000, 398000, 10, 5, 5),
    ("Pinturas látex", "Kolortex", "Látex interior Gris perla 4 L", 98000, 142000, 10, 5, 6),
    ("Pinturas látex", "Kolortex", "Látex económico Blanco 18 L", 205000, 289000, 10, 8, 8),
    ("Esmaltes sintéticos", "Brillomax", "Esmalte sintético brillante Blanco 1 L", 42000, 62000, 10, 9, 15),
    ("Esmaltes sintéticos", "Brillomax", "Esmalte sintético brillante Negro 1 L", 42000, 62000, 10, 8, 15),
    ("Esmaltes sintéticos", "Brillomax", "Esmalte sintético Rojo bermellón 1 L", 45000, 66000, 10, 5, 8),
    ("Esmaltes sintéticos", "Brillomax", "Esmalte sintético Verde inglés 1 L", 45000, 66000, 10, 4, 8),
    ("Esmaltes sintéticos", "Brillomax", "Esmalte 3 en 1 antióxido Gris 4 L", 158000, 225000, 10, 5, 5),
    ("Esmaltes sintéticos", "Guaraní Química", "Convertidor de óxido Gris 1 L", 39000, 57000, 10, 6, 10),
    ("Esmaltes sintéticos", "Guaraní Química", "Esmalte al agua satinado Blanco 1 L", 51000, 74000, 10, 4, 8),
    ("Barnices y protectores", "Guaraní Química", "Barniz marino brillante 1 L", 58000, 85000, 10, 5, 8),
    ("Barnices y protectores", "Guaraní Química", "Protector para madera Cedro 4 L", 165000, 236000, 10, 4, 5),
    ("Barnices y protectores", "Guaraní Química", "Laca poliuretánica transparente 1 L", 67000, 97000, 10, 3, 5),
    ("Barnices y protectores", "Kolortex", "Impregnante para deck Natural 4 L", 172000, 245000, 10, 3, 4),
    ("Impermeabilizantes", "Kolortex", "Membrana líquida para techos Blanca 20 kg", 395000, 559000, 10, 6, 5),
    ("Impermeabilizantes", "Kolortex", "Membrana líquida para techos Roja 4 kg", 99000, 142000, 10, 4, 6),
    ("Impermeabilizantes", "Guaraní Química", "Sellador de grietas elastomérico 1 kg", 36000, 52000, 10, 5, 10),
    ("Impermeabilizantes", "Guaraní Química", "Hidrófugo para paredes 4 L", 88000, 128000, 10, 3, 5),
    ("Rodillos y pinceles", "ProPincel", "Rodillo de lana 23 cm", 26000, 39000, 10, 9, 15),
    ("Rodillos y pinceles", "ProPincel", "Rodillo antigota 18 cm", 21000, 32000, 10, 6, 12),
    ("Rodillos y pinceles", "ProPincel", "Rodillo de espuma 10 cm", 7500, 12000, 10, 6, 20),
    ("Rodillos y pinceles", "ProPincel", "Pincel cerda virgen N.º 1", 6500, 10500, 10, 7, 25),
    ("Rodillos y pinceles", "ProPincel", "Pincel cerda virgen N.º 2", 9500, 15000, 10, 7, 25),
    ("Rodillos y pinceles", "ProPincel", "Pincel cerda virgen N.º 3", 13000, 20000, 10, 6, 20),
    ("Rodillos y pinceles", "ProPincel", "Pincel angular 2\"", 15000, 23000, 10, 4, 12),
    ("Rodillos y pinceles", "ProPincel", "Bandeja plástica para rodillo", 11000, 17000, 10, 7, 15),
    ("Rodillos y pinceles", "ProPincel", "Extensor telescópico 2 m", 38000, 58000, 10, 4, 6),
    ("Herramientas", "Fortex", "Espátula de acero 8 cm", 12000, 19000, 10, 6, 12),
    ("Herramientas", "Fortex", "Llana dentada 28 cm", 24000, 37000, 10, 3, 6),
    ("Herramientas", "Tecnofix", "Pistola para pintar eléctrica 650 W", 285000, 419000, 10, 3, 3),
    ("Herramientas", "Tecnofix", "Compresor de aire 24 L 2 HP", 980000, 1390000, 10, 1, 2),
    ("Herramientas", "Fortex", "Escalera de aluminio 6 peldaños", 340000, 485000, 10, 2, 3),
    ("Herramientas", "Tecnofix", "Lijadora orbital 240 W", 265000, 389000, 10, 2, 3),
    ("Lijas y abrasivos", "Abrasol", "Lija al agua grano 220", 2600, 4500, 10, 9, 60),
    ("Lijas y abrasivos", "Abrasol", "Lija para madera grano 120", 2400, 4000, 10, 8, 60),
    ("Lijas y abrasivos", "Abrasol", "Disco de lija 115 mm grano 80", 4800, 7800, 10, 5, 30),
    ("Lijas y abrasivos", "Abrasol", "Taco lijador de goma", 9000, 14500, 10, 3, 10),
    ("Solventes", "Guaraní Química", "Thinner estándar 1 L", 12500, 19000, 10, 10, 30),
    ("Solventes", "Guaraní Química", "Thinner estándar 5 L", 55000, 82000, 10, 6, 10),
    ("Solventes", "Guaraní Química", "Aguarrás mineral 1 L", 14000, 21500, 10, 6, 15),
    ("Solventes", "Guaraní Química", "Removedor de pintura en gel 1 L", 38000, 56000, 10, 3, 6),
    ("Accesorios de pintura", "Fortex", "Cinta de enmascarar 24 mm x 40 m", 5800, 9000, 10, 9, 40),
    ("Accesorios de pintura", "Fortex", "Cinta de enmascarar 48 mm x 40 m", 10500, 16000, 10, 6, 25),
    ("Accesorios de pintura", "Fortex", "Nylon cobertor 4 x 5 m", 6500, 10500, 10, 7, 30),
    ("Accesorios de pintura", "Colorplus", "Masilla para paredes interior 6 kg", 52000, 76000, 10, 6, 8),
    ("Accesorios de pintura", "Colorplus", "Enduido plástico interior 4 L", 47000, 69000, 10, 5, 8),
    ("Accesorios de pintura", "Colorplus", "Fijador sellador al agua 4 L", 68000, 99000, 10, 6, 8),
    ("Accesorios de pintura", "Colorplus", "Entonador universal Rojo óxido 120 ml", 8500, 13500, 10, 5, 20),
    ("Accesorios de pintura", "Colorplus", "Entonador universal Azul 120 ml", 8500, 13500, 10, 4, 20),
    ("Accesorios de pintura", "Colorplus", "Entonador universal Amarillo 120 ml", 8500, 13500, 10, 4, 20),
    ("Accesorios de pintura", "Tecnofix", "Silicona acética transparente 280 ml", 15500, 24000, 10, 6, 15),
    ("Accesorios de pintura", "Tecnofix", "Espuma de poliuretano 500 ml", 29000, 44000, 10, 4, 10),
    ("Aerosoles", "Brillomax", "Aerosol esmalte Negro mate 400 ml", 18500, 28000, 10, 7, 20),
    ("Aerosoles", "Brillomax", "Aerosol esmalte Blanco brillante 400 ml", 18500, 28000, 10, 7, 20),
    ("Aerosoles", "Brillomax", "Aerosol Aluminio alta temperatura 400 ml", 24000, 36000, 10, 4, 10),
    ("Aerosoles", "Brillomax", "Aerosol fluorescente Naranja 400 ml", 21000, 32000, 10, 3, 10),
    ("Ferretería y seguridad", "Tecnofix", "Tornillo autoperforante 10 x 1\" (caja 100)", 19000, 29000, 10, 5, 15),
    ("Ferretería y seguridad", "Tecnofix", "Taco Fischer N.º 8 (bolsa 50)", 9500, 15000, 10, 5, 20),
    ("Ferretería y seguridad", "Fortex", "Guantes de nitrilo (par)", 6500, 11000, 10, 6, 25),
    ("Ferretería y seguridad", "Fortex", "Barbijo con filtro de carbón", 11000, 18000, 10, 5, 20),
    ("Ferretería y seguridad", "Fortex", "Antiparras de seguridad", 13500, 21000, 10, 3, 10),
    ("Ferretería y seguridad", "Fortex", "Mameluco descartable", 22000, 34000, 10, 2, 8),
]
SIN_REPOSICION = 4  # productos que en las últimas semanas no se reponen: el dashboard muestra stock bajo

NOMBRES = ["Juan", "María", "Carlos", "Ana", "Luis", "Rosa", "Pedro", "Lucía", "Jorge", "Elena", "Diego", "Sofía",
           "Miguel", "Laura", "Ramón", "Celeste", "Hugo", "Liz", "Óscar", "Fátima", "Derlis", "Mirna", "Nelson", "Gloria"]
APELLIDOS = ["González", "Benítez", "Martínez", "López", "Giménez", "Vera", "Ortiz", "Duarte", "Rojas", "Cáceres",
             "Acosta", "Romero", "Villalba", "Insfrán", "Báez", "Ayala", "Ferreira", "Galeano", "Florentín", "Ríos"]
EMPRESAS_CLIENTES = [  # razón social, RUC sin DV, dirección, crédito, cheque, descuento %
    ("Constructora Paraná S.A.", "80056412", "Avda. Santa Teresa 2560, Asunción", 25_000_000, True, 8),
    ("Inmobiliaria Las Lomas S.R.L.", "80071935", "Calle Dr. Morra 1120, Asunción", 12_000_000, True, 5),
    ("Pinturas y Reformas Jara", "4387120", "Calle Juan de Salazar 845, Asunción", 6_000_000, False, 5),
    ("Colegio San Blas", "80034178", "Avda. Artigas 3880, Asunción", 8_000_000, True, 3),
    ("Carpintería El Lapacho", "3958214", "Ruta Mcal. Estigarribia km 12, San Lorenzo", 4_000_000, False, 0),
    ("Mantenimiento Integral Mburucuyá S.A.", "80098211", "Avda. Mburucuyá 4321, Asunción", 15_000_000, True, 6),
    ("Taller de Chapería Don Ramón", "2741896", "Calle Mcal. Estigarribia 233, Luque", 3_000_000, False, 0),
    ("Condominio Torres del Lago", "80109977", "Avda. Aviadores del Chaco 2950, Asunción", 10_000_000, True, 4),
]
DIRECCIONES = ["Barrio Villa Morra, Asunción", "Barrio Recoleta, Asunción", "Barrio San Vicente, Asunción",
               "Centro, San Lorenzo", "Barrio Laurelty, Luque", "Centro, Fernando de la Mora", "Barrio Herrera, Asunción",
               "Centro, Lambaré", "Barrio Las Mercedes, Asunción", "Ñemby"]
USUARIOS = [  # nombre, apellido, usuario del e-mail, rol
    ("Lucía", "Giménez", "lucia.gimenez", "GERENTE"),
    ("Marcos", "Benítez", "marcos.benitez", "VENDEDOR"),
    ("Rocío", "Duarte", "rocio.duarte", "VENDEDOR"),
    ("Javier", "Ortiz", "javier.ortiz", "DELIVERY"),
]
FUNCIONARIOS = [  # nombre, apellido, cédula, cargo, salario
    ("Lucía", "Giménez", "3512874", "Encargada de local", 6_500_000),
    ("Marcos", "Benítez", "4126598", "Vendedor", 3_800_000),
    ("Rocío", "Duarte", "4780215", "Vendedora", 3_800_000),
    ("Javier", "Ortiz", "5021477", "Repartidor", 3_200_000),
    ("Ramón", "Villalba", "2984513", "Colorista (laboratorio)", 4_200_000),
    ("Gloria", "Ferreira", "3871206", "Cajera", 3_500_000),
    ("Derlis", "Galeano", "5317788", "Depósito", 3_100_000),
    ("Celeste", "Ríos", "4459102", "Administración", 4_600_000),
]
COLORES_LAB = ["Verde menta", "Azul petróleo", "Terracota", "Amarillo patito", "Gris cemento", "Coral", "Beige arena",
               "Celeste cielo", "Verde oliva", "Rosa viejo", "Ocre", "Lila suave", "Durazno", "Gris topo", "Azul francia"]
BASES_LAB = [("Látex interior", "4 L", 160000), ("Látex interior", "18 L", 560000), ("Látex exterior", "4 L", 195000),
             ("Látex exterior", "18 L", 690000), ("Esmalte sintético", "1 L", 78000), ("Esmalte sintético", "4 L", 265000)]
GASTOS_FIJOS = [(5, "Alquiler del local", 7_500_000), (10, "ANDE - energía eléctrica", 1_350_000),
                (10, "ESSAP - agua", 180_000), (12, "Internet y telefonía", 420_000), (15, "Contador externo", 1_800_000),
                (20, "Seguridad y monitoreo", 650_000)]
GASTOS_VARIOS = [("Combustible reparto", 250_000, 450_000), ("Bolsas y artículos de limpieza", 80_000, 220_000),
                 ("Mantenimiento de la máquina tintométrica", 350_000, 900_000), ("Viáticos", 60_000, 180_000),
                 ("Reparación de la moto", 150_000, 600_000), ("Útiles de oficina", 45_000, 150_000),
                 ("Publicidad en redes sociales", 300_000, 800_000)]


def dv_ruc(numero: str) -> int:
    total, peso = 0, 2
    for digito in reversed(numero):
        total += int(digito) * peso
        peso = peso + 1 if peso < 11 else 2
    resto = total % 11
    return 11 - resto if resto > 1 else 0


def ruc(numero: str) -> str:
    return f"{numero}-{dv_ruc(numero)}"


def ean13(base12: str) -> str:
    suma = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base12))
    return base12 + str((10 - suma % 10) % 10)


def en(dia: date, hora: int, minuto: int = 0) -> datetime:
    return datetime.combine(dia, time(hora, minuto), tzinfo=PY)


esquemas = None  # schemas (se importa en main, después de leer los argumentos)


class Poblador:
    def __init__(self, s, db_factory, empresa_id: int, meses: int, semilla: int, aviso=print):
        self.s = s                      # módulo server (funciones y modelos de la API)
        self.sesion = db_factory
        self.aviso = aviso
        self.empresa_id = empresa_id
        self.rnd = random.Random(semilla)
        self.hoy = datetime.now(PY).date()
        self.inicio = self.hoy - timedelta(days=meses * 30)
        self.resumen = {}

    def contar(self, clave: str, n: int = 1):
        self.resumen[clave] = self.resumen.get(clave, 0) + n

    # ---------------------------------------------------------------- maestros
    async def maestros(self):
        s, m = self.s, self.s
        async with self.sesion() as db:
            import catalogo
            await catalogo.asegurar_permisos(db, catalogo.PERMISOS_BASE)
            roles = await catalogo.crear_roles_base(db, self.empresa_id)
            admin = (await db.execute(s.select(m.Usuario).join(m.UsuarioRol, m.UsuarioRol.usuario_id == m.Usuario.id)
                                      .join(m.Rol, m.Rol.id == m.UsuarioRol.rol_id)
                                      .where(m.Usuario.empresa_id == self.empresa_id, m.Usuario.activo == True)
                                      .order_by(m.Usuario.id))).scalars().first()
            if admin is None:
                raise NoSePuede("La empresa no tiene usuarios: hacé el alta (/alta) antes de poblar la demo")
            self.admin_id = admin.id

            # Usuarios de la demo (contraseña aleatoria: se muestra al final)
            self.claves = {}
            self.vendedores, self.repartidor_id = [admin.id], None
            dominio = "demo.ethercloud.co"
            for nombre, apellido, usuario, rol in USUARIOS:
                email = f"{usuario}@{dominio}"
                u = (await db.execute(s.select(m.Usuario).where(m.Usuario.email == email))).scalar_one_or_none()
                if u is None:
                    clave = secrets.token_urlsafe(9)
                    u = m.Usuario(empresa_id=self.empresa_id, email=email, nombre=nombre, apellido=apellido,
                                  telefono=f"0981 {self.rnd.randint(100, 999)} {self.rnd.randint(100, 999)}",
                                  password_hash=s.bcrypt.hashpw(clave.encode(), s.bcrypt.gensalt()).decode(), activo=True)
                    db.add(u)
                    await db.flush()
                    db.add(m.UsuarioRol(usuario_id=u.id, rol_id=roles[rol].id))
                    self.claves[email] = clave
                    self.contar("usuarios")
                if rol in ("VENDEDOR", "GERENTE"):
                    self.vendedores.append(u.id)
                if rol == "DELIVERY":
                    self.repartidor_id = u.id

            # Almacenes
            almacenes = (await db.execute(s.select(m.Almacen).where(m.Almacen.empresa_id == self.empresa_id)
                                          .order_by(m.Almacen.id))).scalars().all()
            if not almacenes:
                almacenes = [m.Almacen(empresa_id=self.empresa_id, nombre="Salón de ventas", ubicacion="Local principal"),
                             m.Almacen(empresa_id=self.empresa_id, nombre="Depósito central", ubicacion="Fondo del local")]
                db.add_all(almacenes)
                await db.flush()
            self.almacen_id = almacenes[0].id
            # Lo voluminoso o caro (baldes de 18 L, membranas, herramientas) se guarda en el segundo almacén
            self.deposito_id = almacenes[1].id if len(almacenes) > 1 else almacenes[0].id

            categorias = {}
            for nombre in CATEGORIAS:
                c = m.Categoria(empresa_id=self.empresa_id, nombre=nombre)
                db.add(c)
                categorias[nombre] = c
            marcas = {}
            for nombre in MARCAS:
                x = m.Marca(empresa_id=self.empresa_id, nombre=nombre)
                db.add(x)
                marcas[nombre] = x
            proveedores, proveedor_de_marca = [], {}
            for nombre, numero, direccion, telefono, email, de_marcas in PROVEEDORES:
                p = m.Proveedor(empresa_id=self.empresa_id, nombre=nombre, ruc=ruc(numero), direccion=direccion,
                                telefono=telefono, email=email, estado=True)
                db.add(p)
                proveedores.append(p)
                for marca in de_marcas:
                    proveedor_de_marca.setdefault(marca, p)
            await db.flush()
            self.contar("categorías", len(categorias))
            self.contar("marcas", len(marcas))
            self.contar("proveedores", len(proveedores))

            self.productos = []  # dicts con id, precio, costo, popularidad, mínimo, proveedor
            prefijo = f"78400{self.empresa_id % 100:02d}{self.rnd.randint(10, 99)}"
            existentes = set((await db.execute(s.select(m.Producto.codigo_barra).where(m.Producto.codigo_barra.isnot(None))))
                             .scalars().all())
            for i, (cat, marca, nombre, costo, precio, iva, pop, minimo) in enumerate(PRODUCTOS):
                codigo = ean13(f"{prefijo}{i:03d}")
                while codigo in existentes:
                    codigo = ean13(f"{prefijo[:-2]}{self.rnd.randint(10, 99)}{i:03d}")
                prov = proveedor_de_marca[marca]
                p = m.Producto(empresa_id=self.empresa_id, categoria_id=categorias[cat].id, marca_id=marcas[marca].id,
                               nombre=nombre, descripcion=f"{nombre} · {marca}", codigo_barra=codigo,
                               precio_venta=Decimal(precio), precio_costo=Decimal(costo), proveedor_id=prov.id,
                               stock_minimo=minimo, activo=True, tasa_iva=iva,
                               creado_en=en(self.inicio - timedelta(days=3), 9))
                db.add(p)
                await db.flush()
                db.add(m.ProveedorProducto(proveedor_id=prov.id, producto_id=p.id, sku=f"{marca[:3].upper()}-{1000 + i}",
                                           costo=Decimal(costo)))
                self.productos.append({"id": p.id, "nombre": nombre, "precio": precio, "costo": costo, "pop": pop,
                                       "minimo": minimo, "proveedor_id": prov.id, "categoria": cat})
            self.contar("productos", len(self.productos))
            self.sin_reposicion = {p["id"] for p in self.rnd.sample([p for p in self.productos if p["pop"] >= 5], SIN_REPOSICION)}

            # Clientes
            self.clientes = []  # dicts: id, credito, cheque, b2b, peso, direccion
            ocasional = m.Cliente(empresa_id=self.empresa_id, nombre="Consumidor Final", ruc="44444401-7",
                                  limite_credito=Decimal(1), estado=True)
            db.add(ocasional)
            for razon, numero, direccion, credito, cheque, descuento in EMPRESAS_CLIENTES:
                c = m.Cliente(empresa_id=self.empresa_id, nombre=razon, ruc=ruc(numero), direccion=direccion,
                              telefono=f"021 {self.rnd.randint(200, 699)} {self.rnd.randint(100, 999)}",
                              email=f"compras@{razon.split()[0].lower().replace('í', 'i')}.com.py",
                              acepta_cheque=cheque, descuento_porcentaje=Decimal(descuento),
                              limite_credito=Decimal(credito), tipo_contribuyente=2 if numero.startswith("80") else 1,
                              estado=True)
                db.add(c)
                self.clientes.append((c, {"credito": True, "b2b": True, "peso": 6}))
            usados = set()
            for _ in range(34):
                nombre, apellido = self.rnd.choice(NOMBRES), self.rnd.choice(APELLIDOS)
                while (nombre, apellido) in usados:
                    nombre, apellido = self.rnd.choice(NOMBRES), self.rnd.choice(APELLIDOS)
                usados.add((nombre, apellido))
                cedula = str(self.rnd.randint(1_200_000, 6_900_000))
                con_ruc = self.rnd.random() < 0.45
                credito = self.rnd.random() < 0.3
                c = m.Cliente(empresa_id=self.empresa_id, nombre=nombre, apellido=apellido, cedula=cedula,
                              ruc=ruc(cedula) if con_ruc else None,
                              direccion=self.rnd.choice(DIRECCIONES) if self.rnd.random() < 0.7 else None,
                              telefono=f"09{self.rnd.choice([71, 72, 73, 81, 82, 83, 84, 85, 91, 92, 94, 95, 96, 97, 98, 99])} "
                                       f"{self.rnd.randint(100, 999)} {self.rnd.randint(100, 999)}",
                              email=(f"{nombre.lower()}.{apellido.lower()}@correo.com.py".translate(str.maketrans("áéíóúñÓÁ", "aeiounoa"))
                                     if self.rnd.random() < 0.5 else None),
                              acepta_cheque=False, descuento_porcentaje=Decimal(self.rnd.choice([0, 0, 0, 0, 3, 5])),
                              limite_credito=Decimal(self.rnd.choice([1_500_000, 2_500_000, 4_000_000]) if credito else 1),
                              estado=True)
                db.add(c)
                self.clientes.append((c, {"credito": credito, "b2b": False, "peso": self.rnd.choice([1, 1, 2, 3])}))
            await db.flush()
            self.ocasional_id = ocasional.id
            self.clientes = [dict(id=c.id, direccion=c.direccion, **extra) for c, extra in self.clientes]
            self.contar("clientes", len(self.clientes) + 1)

            # Funcionarios y flota
            self.funcionarios = []
            for nombre, apellido, cedula, cargo, salario in FUNCIONARIOS:
                f = m.Funcionario(empresa_id=self.empresa_id, nombre=nombre, apellido=apellido, cedula=cedula, cargo=cargo,
                                  salario_base=Decimal(salario), ips=Decimal(round(salario * 0.09)), activo=True,
                                  fecha_nacimiento=date(self.rnd.randint(1975, 2002), self.rnd.randint(1, 12), self.rnd.randint(1, 28)))
                db.add(f)
                self.funcionarios.append(f)
            vehiculos = [
                m.Vehiculo(empresa_id=self.empresa_id, tipo=m.TipoVehiculo.MOTO, chapa="AAKD 215",
                           vencimiento_habilitacion=self.hoy + timedelta(days=12), vencimiento_cedula_verde=self.hoy + timedelta(days=210)),
                m.Vehiculo(empresa_id=self.empresa_id, tipo=m.TipoVehiculo.CAMIONETA, chapa="AAMP 734",
                           vencimiento_habilitacion=self.hoy + timedelta(days=95), vencimiento_cedula_verde=self.hoy + timedelta(days=400)),
                m.Vehiculo(empresa_id=self.empresa_id, tipo=m.TipoVehiculo.AUTOMOVIL, chapa="AAGT 908",
                           vencimiento_habilitacion=self.hoy + timedelta(days=160), vencimiento_cedula_verde=self.hoy + timedelta(days=25)),
            ]
            db.add_all(vehiculos)
            await db.flush()
            self.vehiculos = [v.id for v in vehiculos]
            self.funcionarios = [f.id for f in self.funcionarios]
            self.contar("funcionarios", len(self.funcionarios))
            self.contar("vehículos", len(vehiculos))
            await db.commit()

    # ---------------------------------------------------------------- compras (entradas de stock)
    async def comprar(self, db, dia: date, pedidos: list, inicial: bool = False):
        """pedidos: [(producto, cantidad)] de un mismo proveedor. Igual que /stock/entrada: suma al stock, lote
        FIFO con su costo, costo promedio en el producto y, a crédito, una deuda con el proveedor."""
        s, m = self.s, self.s
        ts = en(dia, 7, self.rnd.randint(30, 59))
        transcurrido = (dia - self.inicio).days / max(1, (self.hoy - self.inicio).days)
        credito = not inicial and self.rnd.random() < 0.55
        factura = f"001-{self.rnd.randint(1, 3):03d}-{self.rnd.randint(1000, 99999):07d}"
        total = Decimal(0)
        for prod, cantidad in pedidos:
            almacen_id = self.deposito_id if prod["precio"] >= 200_000 else self.almacen_id
            costo = Decimal(round(prod["costo"] * (1 + 0.06 * transcurrido) * self.rnd.uniform(0.98, 1.03), -2))
            stock = (await db.execute(s.select(m.StockActual).where(m.StockActual.producto_id == prod["id"],
                                                                    m.StockActual.almacen_id == almacen_id))).scalar_one_or_none()
            actual = stock.cantidad if stock else 0
            if stock:
                stock.cantidad += cantidad
            else:
                db.add(m.StockActual(producto_id=prod["id"], almacen_id=almacen_id, cantidad=cantidad,
                                     alerta_minima=prod["minimo"]))  # el dashboard avisa con esto
            producto = await db.get(m.Producto, prod["id"])
            ponderado = ((Decimal(producto.precio_costo or 0) * actual + costo * cantidad) / (actual + cantidad)).quantize(Decimal(1))
            producto.precio_costo = ponderado
            db.add(m.MovimientoStock(producto_id=prod["id"], almacen_id=almacen_id, tipo=m.TipoMovimientoStock.ENTRADA,
                                     cantidad=cantidad, proveedor_id=prod["proveedor_id"], costo_unitario=costo,
                                     costo_ponderado=ponderado, condicion_pago="credito" if credito else "contado",
                                     fecha_limite_pago=dia + timedelta(days=30) if credito else None,
                                     notas=("Inventario inicial" if inicial else f"Factura {factura}"),
                                     cantidad_restante=cantidad, creado_en=ts))
            total += costo * cantidad
        if credito:
            db.add(m.DeudaProveedor(proveedor_id=pedidos[0][0]["proveedor_id"], monto=total,
                                    descripcion=f"Factura {factura} · {len(pedidos)} productos", fecha_emision=dia,
                                    fecha_limite=dia + timedelta(days=30), pagado=False, creado_en=ts))
        self.contar("compras")

    async def stock_de(self, db, producto_id: int) -> int:
        s, m = self.s, self.s
        return (await db.execute(s.select(s.func_sql.coalesce(s.func_sql.sum(m.StockActual.cantidad), 0))
                                 .where(m.StockActual.producto_id == producto_id))).scalar() or 0

    async def reponer(self, db, dia: date, inicial: bool = False):
        por_proveedor = {}
        ultimas_semanas = (self.hoy - dia).days < 25
        for prod in self.productos:
            if not inicial and ultimas_semanas and prod["id"] in self.sin_reposicion:
                continue
            stock = 0 if inicial else await self.stock_de(db, prod["id"])
            if inicial or stock < prod["minimo"] * 1.6:
                objetivo = prod["minimo"] * self.rnd.randint(3, 5) + prod["pop"] * 3
                if objetivo > stock:
                    por_proveedor.setdefault(prod["proveedor_id"], []).append((prod, objetivo - stock))
        for pedidos in por_proveedor.values():
            await self.comprar(db, dia, pedidos, inicial)

    # ---------------------------------------------------------------- ventas
    def elegir_items(self, b2b: bool) -> list:
        pesos = [p["pop"] ** 2 for p in self.productos]
        n = self.rnd.choices([1, 2, 3, 4, 5, 6], weights=[30, 28, 20, 12, 6, 4])[0] + (1 if b2b else 0)
        elegidos = {}
        for p in self.rnd.choices(self.productos, weights=pesos, k=n):
            caro = p["precio"] > 300_000
            maximo = 2 if caro else (12 if p["precio"] < 20_000 else 4)
            cantidad = self.rnd.randint(1, maximo) * (self.rnd.choice([1, 2, 3]) if b2b and not caro else 1)
            elegidos[p["id"]] = (p, elegidos.get(p["id"], (p, 0))[1] + cantidad)
        return list(elegidos.values())

    async def nueva_materia(self, db, dia: date):
        m = self.s
        base, envase, precio = self.rnd.choice(BASES_LAB)
        color = self.rnd.choice(COLORES_LAB)
        materia = m.MateriaLaboratorio(empresa_id=self.empresa_id, nombre=f"{base.upper()} {color.upper()} {envase}",
                                       descripcion=f"Mezcla tintométrica a pedido: {base.lower()} {envase}, color {color.lower()}",
                                       precio=Decimal(round(precio * self.rnd.uniform(0.95, 1.1), -3)),
                                       estado=m.EstadoMateria.DISPONIBLE, creado_en=en(dia, 8, self.rnd.randint(0, 59)))
        db.add(materia)
        await db.commit()  # antes de la venta: si la venta se rehace (crédito agotado), la mezcla sigue ahí
        self.contar("mezclas de laboratorio")
        return materia

    async def vender(self, db, dia: date, ts: datetime, pendiente: bool = False):
        s, m = self.s, self.s
        if self.rnd.random() < 0.32:
            cliente = {"id": self.ocasional_id, "credito": False, "b2b": False, "direccion": None}
        else:
            cliente = self.rnd.choices(self.clientes, weights=[c["peso"] for c in self.clientes])[0]
        items = []
        for prod, cantidad in self.elegir_items(cliente["b2b"]):
            disponible = await self.stock_de(db, prod["id"])
            if disponible <= 0:
                continue
            items.append(esquemas.VentaItemCreate(producto_id=prod["id"], cantidad=min(cantidad, disponible),
                                           precio_unitario=Decimal(prod["precio"])))
        if self.rnd.random() < 0.07:
            materia = await self.nueva_materia(db, dia)
            items.append(esquemas.VentaItemCreate(materia_laboratorio_id=materia.id, cantidad=1, precio_unitario=materia.precio,
                                           observaciones="Preparado en el laboratorio"))
        if not items:
            return None
        if cliente["credito"] and self.rnd.random() < (0.55 if cliente["b2b"] else 0.35):
            tipo = m.TipoPago.CREDITO
        else:
            tipo = self.rnd.choices([m.TipoPago.EFECTIVO, m.TipoPago.TARJETA, m.TipoPago.TRANSFERENCIA, m.TipoPago.CHEQUE],
                                    weights=[52, 26, 18, 4])[0]
        cliente_db = await db.get(m.Cliente, cliente["id"])
        if tipo == m.TipoPago.CHEQUE and not cliente_db.acepta_cheque:
            tipo = m.TipoPago.TRANSFERENCIA
        delivery = bool(cliente["direccion"]) and self.rnd.random() < (0.35 if cliente["b2b"] else 0.12)
        datos = s.VentaCreate(empresa_id=self.empresa_id, cliente_id=cliente["id"], usuario_id=self.rnd.choice(self.vendedores),
                              tipo_pago=tipo, es_delivery=delivery, items=items)
        try:
            venta = await s.armar_venta(db, datos, pendiente)
        except s.HTTPException:  # crédito agotado: paga en efectivo
            await db.rollback()
            datos.tipo_pago = m.TipoPago.EFECTIVO
            venta = await s.armar_venta(db, datos, pendiente)
        await db.commit()
        if not pendiente:
            await s.confirmar_venta(venta.id, db=db)
        await self.fechar_venta(db, venta.id, ts)
        self.contar("ventas pendientes" if pendiente else "ventas")
        return venta

    async def fechar_venta(self, db, venta_id: int, ts: datetime):
        s, m = self.s, self.s
        await db.execute(s.update(m.Venta).where(m.Venta.id == venta_id).values(creado_en=ts))
        await db.execute(s.update(m.MovimientoStock).where(m.MovimientoStock.referencia_tipo == "venta",
                                                           m.MovimientoStock.referencia_id == venta_id).values(creado_en=ts))
        await db.execute(s.update(m.CreditoCliente).where(m.CreditoCliente.venta_id == venta_id)
                         .values(fecha_venta=ts.date(), creado_en=ts))
        await db.commit()

    # ---------------------------------------------------------------- cobranzas, pagos y entregas
    async def cobrar(self, db, dia: date):
        """Pagos de créditos: la mayoría paga entre 10 y 45 días; algunos en cuotas; unos pocos quedan atrasados."""
        s, m = self.s, self.s
        creditos = (await db.execute(s.select(m.CreditoCliente).join(m.Cliente)
                                     .where(m.Cliente.empresa_id == self.empresa_id, m.CreditoCliente.pagado == False,
                                            m.CreditoCliente.fecha_venta <= dia - timedelta(days=10)))).scalars().all()
        for c in creditos:
            if c.id % 9 == 0:  # morosos: quedan vencidos para la tarjeta de créditos
                continue
            dias = (dia - c.fecha_venta).days
            if self.rnd.random() > (0.07 if dias < 45 else 0.2):
                continue
            pendiente = Decimal(c.monto_pendiente)
            monto = pendiente if (c.id % 3 or pendiente < 300_000) else (pendiente / 2).quantize(Decimal(1))
            db.add(m.PagoCredito(credito_id=c.id, monto=monto, fecha_pago=en(dia, self.rnd.randint(9, 17), self.rnd.randint(0, 59)),
                                 observacion=self.rnd.choice(["Pago en caja", "Transferencia bancaria", "Cheque al día",
                                                              "Pago parcial", "Efectivo"])))
            c.monto_pendiente = pendiente - monto
            if c.monto_pendiente <= 0:
                c.pagado, c.monto_pendiente = True, Decimal(0)
            self.contar("pagos de créditos")
        deudas = (await db.execute(s.select(m.DeudaProveedor).join(m.Proveedor)
                                   .where(m.Proveedor.empresa_id == self.empresa_id, m.DeudaProveedor.pagado == False,
                                          m.DeudaProveedor.fecha_limite <= dia + timedelta(days=2)))).scalars().all()
        for d in deudas:
            if d.id % 7 != 0 and self.rnd.random() < 0.6:
                d.pagado, d.fecha_pago = True, dia
                self.contar("deudas a proveedores pagadas")
        await db.commit()

    async def entregas(self, db, dia: date, cerrar: bool):
        s, m = self.s, self.s
        pendientes = (await db.execute(s.select(m.Entrega, m.Venta.creado_en).join(m.Venta)
                                       .where(m.Venta.empresa_id == self.empresa_id,
                                              m.Entrega.estado == m.EstadoEntrega.PENDIENTE))).all()
        for entrega, creada in pendientes:
            if not cerrar and self.rnd.random() < 0.5:
                continue  # hoy: algunas quedan pendientes
            entrega.vehiculo_id = self.rnd.choice(self.vehiculos)
            entrega.responsable_usuario_id = self.repartidor_id or self.admin_id
            entrega.fecha_entrega = creada + timedelta(hours=self.rnd.randint(1, 5))
            entrega.estado = m.EstadoEntrega.ENTREGADO if cerrar else m.EstadoEntrega.EN_CAMINO
            self.contar("entregas")
        await db.commit()

    async def gastos(self, db, dia: date):
        m = self.s
        for dia_mes, motivo, monto in GASTOS_FIJOS:
            if dia.day == dia_mes:
                db.add(m.Gasto(empresa_id=self.empresa_id, monto=Decimal(round(monto * self.rnd.uniform(0.95, 1.08), -3)),
                               responsable_nombre="Celeste Ríos", fecha=dia, motivo=motivo, creado_en=en(dia, 10)))
                self.contar("gastos")
        if dia.weekday() < 6 and self.rnd.random() < 0.22:
            motivo, desde, hasta = self.rnd.choice(GASTOS_VARIOS)
            db.add(m.Gasto(empresa_id=self.empresa_id, monto=Decimal(round(self.rnd.randint(desde, hasta), -3)),
                           responsable_nombre=self.rnd.choice(["Lucía Giménez", "Gloria Ferreira", "Javier Ortiz"]),
                           fecha=dia, motivo=motivo, creado_en=en(dia, 16)))
            self.contar("gastos")

    async def sueldos(self, db, dia: date):
        """Adelantos a mitad de mes y, el último día, los ciclos del mes (pagados salvo el mes en curso)."""
        s, m = self.s, self.s
        if dia.day == 15 or (dia == self.hoy and dia.day > 1):
            for fid in self.rnd.sample(self.funcionarios, 2):
                db.add(m.AdelantoSalario(funcionario_id=fid, monto=Decimal(self.rnd.choice([300_000, 500_000, 800_000])),
                                         creado_en=en(dia, 11)))
                self.contar("adelantos")
            await db.commit()
        manana = dia + timedelta(days=1)
        if manana.day == 1 and manana <= self.hoy:
            mes = dia.strftime("%Y-%m")
            try:
                await s.generar_ciclo_salario(self.empresa_id, mes, db=db)
            except s.HTTPException:
                await db.rollback()
                return
            ciclos = (await db.execute(s.select(m.CicloSalario).join(m.Funcionario)
                                       .where(m.Funcionario.empresa_id == self.empresa_id, m.CicloSalario.periodo == mes))).scalars().all()
            for c in ciclos:
                c.pagado, c.fecha_pago = True, en(manana, 9)
            self.contar("ciclos de sueldo", len(ciclos))
            await db.commit()

    # ---------------------------------------------------------------- historia
    async def historia(self):
        s = self.s
        dias = (self.hoy - self.inicio).days
        async with self.sesion() as db:
            await self.reponer(db, self.inicio - timedelta(days=1), inicial=True)
            await db.commit()
        for n in range(dias + 1):
            dia = self.inicio + timedelta(days=n)
            avance = n / max(1, dias)
            base = {0: 11, 1: 10, 2: 11, 3: 10, 4: 13, 5: 8, 6: 0}[dia.weekday()]
            cantidad = round(base * (0.75 + 0.45 * avance) * (1.25 if dia.month == 12 else 1) * self.rnd.uniform(0.7, 1.3))
            async with self.sesion() as db:
                if dia.weekday() == 0 or n % 5 == 0:
                    await self.reponer(db, dia)
                    await db.commit()
                horas = sorted(en(dia, self.rnd.randint(7, 18), self.rnd.randint(0, 59)) for _ in range(cantidad))
                if dia == self.hoy:
                    ahora = datetime.now(PY)
                    horas = [h if h < ahora else ahora - timedelta(minutes=self.rnd.randint(5, 240)) for h in horas]
                for ts in horas:
                    await self.vender(db, dia, ts)
                await self.entregas(db, dia, cerrar=dia < self.hoy)
                await self.cobrar(db, dia)
                await self.gastos(db, dia)
                await self.sueldos(db, dia)
                await db.commit()
            if n % 15 == 0:
                self.aviso(f"  {dia:%d/%m/%Y}: {self.resumen.get('ventas', 0)} ventas hasta ahora")

    # ---------------------------------------------------------------- toques finales
    async def finales(self):
        s, m = self.s, self.s
        async with self.sesion() as db:
            # Algunas ventas anuladas (devuelven stock como en la pantalla)
            admin = await db.get(m.Usuario, self.admin_id)
            candidatas = (await db.execute(s.select(m.Venta.id).where(
                m.Venta.empresa_id == self.empresa_id, m.Venta.estado == m.EstadoVenta.CONFIRMADA,
                m.Venta.tipo_pago != m.TipoPago.CREDITO, m.Venta.es_delivery == False,
                m.Venta.creado_en < en(self.hoy - timedelta(days=3), 0)).order_by(m.Venta.id))).scalars().all()
            for venta_id in self.rnd.sample(candidatas, min(6, len(candidatas))):
                try:
                    await s.anular_venta(venta_id, None, db=db, usuario=admin)
                    self.contar("ventas anuladas")
                except s.HTTPException:
                    await db.rollback()

            # Pedidos pendientes de confirmar (los que cargó un vendedor o llegaron por la API)
            for _ in range(4):
                await self.vender(db, self.hoy, datetime.now(PY) - timedelta(minutes=self.rnd.randint(10, 300)), pendiente=True)

            # Facturas agrupadas de clientes empresa (boletas del mes pasado)
            hasta = en(self.hoy.replace(day=1), 0)
            for cliente in [c for c in self.clientes if c["b2b"]][:5]:
                ventas = (await db.execute(s.select(m.Venta).where(
                    m.Venta.cliente_id == cliente["id"], m.Venta.estado == m.EstadoVenta.CONFIRMADA, m.Venta.facturada == False,
                    m.Venta.creado_en < hasta, m.Venta.creado_en >= hasta - timedelta(days=31)))).scalars().all()
                contado = [v.id for v in ventas if v.tipo_pago != m.TipoPago.CREDITO][:6]
                if len(contado) >= 2:
                    grupal = await s.crear_factura_grupal(s.FacturaGrupalCreate(empresa_id=self.empresa_id, cliente_id=cliente["id"],
                                                                                venta_ids=contado, cobrar_credito=True), db=db)
                    await db.execute(s.update(m.FacturaGrupal).where(m.FacturaGrupal.id == grupal.id)
                                     .values(creado_en=hasta + timedelta(days=self.rnd.randint(0, 3), hours=10)))
                    await db.commit()
                    self.contar("facturas agrupadas")

            # Presupuestos
            for _ in range(14):
                cliente = self.rnd.choice(self.clientes)
                items = [esquemas.PresupuestoItemCreate(producto_id=p["id"], cantidad=c) for p, c in self.elegir_items(True)]
                creado = await s.crear_presupuesto(s.PresupuestoCreate(empresa_id=self.empresa_id, cliente_id=cliente["id"],
                                                                       usuario_id=self.rnd.choice(self.vendedores), items=items,
                                                                       notas=self.rnd.choice([None, "Validez 15 días",
                                                                                              "Incluye flete dentro de Asunción",
                                                                                              "Precio especial por volumen"])), db=db)
                await db.execute(s.update(m.Presupuesto).where(m.Presupuesto.id == creado["id"] if isinstance(creado, dict) else
                                                               m.Presupuesto.id == creado.id)
                                 .values(creado_en=en(self.hoy - timedelta(days=self.rnd.randint(0, 40)), self.rnd.randint(8, 18))))
                await db.commit()
                self.contar("presupuestos")

            # Mezclas del laboratorio listas para retirar
            for _ in range(8):
                await self.nueva_materia(db, self.hoy - timedelta(days=self.rnd.randint(0, 6)))
            db.add(m.AjusteSistema(clave=MARCA, valor={"fecha": datetime.now(PY).isoformat(), "empresa_id": self.empresa_id}))
            await db.commit()


class NoSePuede(Exception):
    """La base no está en condiciones de poblarse (sin alta, o ya poblada)."""


async def poblar(s, sesion, empresa_id=None, meses=6, semilla=2026, otra_vez=False, aviso=print) -> Poblador:
    """Llena la empresa (por defecto, la primera) con la historia inventada. s es el módulo server."""
    global esquemas
    import schemas as esquemas
    async with sesion() as db:
        empresa = (await db.get(s.Empresa, empresa_id) if empresa_id else
                   (await db.execute(s.select(s.Empresa).order_by(s.Empresa.id))).scalars().first())
        if empresa is None:
            raise NoSePuede("No hay empresa: hacé el alta (/alta) antes de poblar la demo")
        if await db.get(s.AjusteSistema, MARCA) and not otra_vez:
            raise NoSePuede("La demo ya fue poblada (ajuste demo.poblada). Para agregar otra tanda: --otra-vez")
        if otra_vez:
            await db.execute(s.delete(s.AjusteSistema).where(s.AjusteSistema.clave == MARCA))
            await db.commit()
        empresa_id, nombre = empresa.id, empresa.nombre
    aviso(f"Poblando «{nombre}» (empresa {empresa_id}) con {meses} meses de historia...")
    poblador = Poblador(s, sesion, empresa_id, meses, semilla, aviso)
    await poblador.maestros()
    await poblador.historia()
    await poblador.finales()
    return poblador


# ------------------------------------------------------------------ al arrancar la API de la demo
# main se despliega también en instancias de clientes: el poblado automático sólo corre si el backend
# atiende al frontend de la demo (CORS_ORIGINS), y una sola vez (marca demo.poblada).
HOST_DEMO = "demo-erp.ethercloud.co"
CANDADO_POBLAR = 7_311_002_027


def es_instancia_demo(cors_origins: str) -> bool:
    from urllib.parse import urlparse
    hosts = {urlparse(o.strip()).hostname for o in cors_origins.split(",") if o.strip()}
    return hosts == {HOST_DEMO}


ESTADO = "demo.poblado_estado"  # en ajustes_sistema: lo lee GET /api/admin/demo-poblado (sin terminal en Coolify)


async def anotar_estado(s, sesion, **valor):
    """Guarda en qué anda el poblado (lo ven todos los procesos de la API). Nunca hace fallar al poblado."""
    try:
        valor["actualizado"] = datetime.now(PY).isoformat(timespec="seconds")
        async with sesion() as db:
            fila = await db.get(s.AjusteSistema, ESTADO)
            if fila is None:
                db.add(s.AjusteSistema(clave=ESTADO, valor=valor))
            else:
                fila.valor = valor
            await db.commit()
    except Exception:
        pass


async def poblar_al_arrancar(s, logger):
    """Corre en segundo plano al iniciar la API de la demo (o desde POST /api/admin/demo-poblado).
    Con varios procesos, lo hace uno solo."""
    import traceback
    from sqlalchemy import text
    from database import async_session_maker
    try:
        async with s.engine.connect() as candado:
            tomado = (await candado.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": CANDADO_POBLAR})).scalar()
            if not tomado:
                return
            try:
                async with async_session_maker() as db:
                    if await db.get(s.AjusteSistema, MARCA):
                        return
                inicio = datetime.now(PY).isoformat(timespec="seconds")
                await anotar_estado(s, async_session_maker, estado="en curso", inicio=inicio)

                poblador = await poblar(s, async_session_maker, aviso=lambda t: logger.info("Demo: %s", t.strip()))
                await anotar_estado(s, async_session_maker, estado="listo", inicio=inicio, resumen=poblador.resumen,
                                    usuarios_nuevos=list(poblador.claves))
                logger.info("Demo poblada: %s. Usuarios nuevos (contraseña: cambiarla en Usuarios): %s",
                            ", ".join(f"{k} {n}" for k, n in poblador.resumen.items()), ", ".join(poblador.claves) or "ninguno")
            finally:
                await candado.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": CANDADO_POBLAR})
    except NoSePuede as e:
        logger.warning("Demo sin poblar: %s", e)
        await anotar_estado(s, async_session_maker, estado="sin poblar", motivo=str(e))
    except Exception as e:
        logger.exception("Falló el poblado automático de la demo")
        await anotar_estado(s, async_session_maker, estado="error", error=f"{type(e).__name__}: {e}"[:2000],
                            traceback=traceback.format_exc()[-6000:])


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirmar-demo", action="store_true", help="Confirma que es la instancia de DEMO")
    parser.add_argument("--empresa-id", type=int)
    parser.add_argument("--meses", type=int, default=6)
    parser.add_argument("--semilla", type=int, default=2026)
    parser.add_argument("--otra-vez", action="store_true", help="Agrega otra tanda aunque ya se haya poblado")
    args = parser.parse_args()
    if not args.confirmar_demo:
        sys.exit("Esto llena la base con datos INVENTADOS. Sólo para la instancia de demo: python poblar_demo.py --confirmar-demo")

    import server as s  # las mismas funciones y modelos que la API
    from database import async_session_maker

    await s._preparar_base()
    try:
        poblador = await poblar(s, async_session_maker, args.empresa_id, args.meses, args.semilla, args.otra_vez,
                                aviso=lambda t: print(t, flush=True))
    except NoSePuede as e:
        sys.exit(str(e))
    print("\nListo:")
    for clave, n in poblador.resumen.items():
        print(f"  {clave}: {n}")
    if poblador.claves:
        print("\nUsuarios de la demo (guardá las contraseñas: no se vuelven a mostrar):")
        for email, clave in poblador.claves.items():
            print(f"  {email}  {clave}")
    await s.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
