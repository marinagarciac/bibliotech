"""Demostración por consola del dominio de BiblioTech (como el main.py de la Práctica 1).

No necesita servidores ni Docker: usa BibliotecaService y las clases del dominio
directamente. Ejecutar con:  python main.py
"""

from datetime import date, datetime, timedelta

from dominio import BiblioError
from dominio.service import BibliotecaService


def titulo(texto: str) -> None:
    print(f"\n=== {texto} ===")


def main() -> None:
    hoy = date.today()
    s = BibliotecaService("Biblioteca Municipal de Ejemplo", "Plaza Mayor 1")

    titulo("Personal y socios")
    admin = s.alta_empleado("Laura Directora", "laura@biblio.es", "admin-segura-1", rol="administrador")
    biblio = s.alta_empleado("Pablo Mostrador", "pablo@biblio.es", "mostrador-123", turno="tarde")
    ana = s.registrar_socio("Ana García", "ana@correo.es", "contraseña-ana")
    luis = s.registrar_socio("Luis Pérez", "luis@correo.es", "contraseña-luis")
    for u in (admin, biblio, ana, luis):
        print(u)
    print("Login de Ana correcto:", s.login("ana@correo.es", "contraseña-ana").nombre)

    titulo("Catálogo")
    gm = s.añadir_autor("Gabriel García Márquez", "colombiana")
    cien = s.añadir_obra("libro", "Cien años de soledad", [gm.id], isbn="978-84-376-0494-7",
                         num_paginas=471, anio=1967, categoria="Novela")
    revista = s.añadir_obra("revista", "Investigación y Ciencia", issn="0210-136X", numero=560,
                            anio=2023, categoria="Divulgación")
    peli = s.añadir_obra("multimedia", "El viaje de Chihiro", formato="DVD", duracion_min=125,
                         anio=2001, categoria="Cine")
    s.añadir_ejemplar(cien.id, "EJ-0001", "Planta 1 - N-12")
    s.añadir_ejemplar(revista.id, "EJ-0002", "Hemeroteca")
    s.añadir_ejemplar(peli.id, "EJ-0003", "Mediateca")
    for obra in s.buscar():
        print(obra, f"-> {len(obra.ejemplares_disponibles())} disponible(s)")
    print("Búsqueda 'márquez':", [o.titulo for o in s.buscar("márquez")])

    titulo("Préstamo y devolución con retraso")
    p1 = s.registrar_prestamo(biblio.num_empleado, ana.num_socio, "EJ-0001", hoy - timedelta(days=20))
    print(p1)
    multa = s.registrar_devolucion(biblio.num_empleado, p1.id, hoy)
    print("Multa generada:", multa)
    try:
        s.registrar_prestamo(biblio.num_empleado, ana.num_socio, "EJ-0002")
    except BiblioError as e:
        print("Ana no puede llevarse otro:", e)
    s.pagar_multa(multa.id)
    print("Multa pagada. ¿Ana puede tomar prestado?", ana.puede_tomar_prestado())

    titulo("Reserva con lista de espera")
    p2 = s.registrar_prestamo(biblio.num_empleado, ana.num_socio, "EJ-0001")
    r = s.reservar(luis.num_socio, cien.id)
    print(r, "- posición en la lista:", s.reservas_pendientes(cien.id).index(r) + 1)
    try:
        s.renovar_prestamo(p2.id)
    except BiblioError as e:
        print("Ana no puede renovar:", e)
    s.registrar_devolucion(biblio.num_empleado, p2.id)
    print("Tras la devolución:", r, "- expira", r.fecha_expiracion.strftime("%d/%m %H:%M"))
    p3 = s.registrar_prestamo(biblio.num_empleado, luis.num_socio, "EJ-0001")
    print("Luis recoge su reserva:", p3, "->", r.estado.value)
    s.renovar_prestamo(p3.id)
    print("Renovado:", p3)

    titulo("Reserva que caduca a las 48 h")
    r2 = s.reservar(ana.num_socio, peli.id)
    print(r2)
    caducadas = s.expirar_reservas(datetime.now() + timedelta(hours=49))
    print("Caducadas:", [str(x) for x in caducadas])

    titulo("Estadísticas (administrador)")
    for clave, valor in s.estadisticas(admin.num_empleado, hoy - timedelta(days=30), hoy).items():
        print(f"  {clave}: {valor}")


if __name__ == "__main__":
    main()
