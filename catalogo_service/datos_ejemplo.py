"""Catálogo de ejemplo para la demo (solo si la base de datos está vacía).

Son datos inventados para probar; los ISBN/ISSN tienen formato válido pero no
hay que tomarlos como referencias bibliográficas reales.
"""

from sqlalchemy.orm import Session

from .models import AutorDB, EjemplarDB, ObraDB

AUTORES = [
    ("Gabriel García Márquez", "colombiana"),
    ("Carmen Martín Gaite", "española"),
    ("Miguel de Cervantes", "española"),
    ("Isabel Allende", "chilena"),
    ("Hayao Miyazaki", "japonesa"),
    ("Robert C. Martin", "estadounidense"),
]

# (tipo, título, autores, año, categoría, campos propios, nº de ejemplares)
OBRAS = [
    ("libro", "Cien años de soledad", [0], 1967, "Novela", {"isbn": "978-84-376-0494-7", "num_paginas": 471}, 3),
    ("libro", "El cuarto de atrás", [1], 1978, "Novela", {"isbn": "978-84-233-5000-1", "num_paginas": 211}, 2),
    ("libro", "Don Quijote de la Mancha", [2], 1605, "Clásicos", {"isbn": "978-84-206-5000-2", "num_paginas": 1376}, 2),
    ("libro", "La casa de los espíritus", [3], 1982, "Novela", {"isbn": "978-84-9759-000-3", "num_paginas": 512}, 1),
    ("libro", "Clean Architecture", [5], 2017, "Informática", {"isbn": "978-0-13-449416-6", "num_paginas": 432}, 2),
    ("revista", "Investigación y Ciencia", [], 2023, "Divulgación", {"issn": "0210-136X", "numero": 560}, 1),
    ("multimedia", "El viaje de Chihiro", [4], 2001, "Cine", {"formato": "DVD", "duracion_min": 125}, 1),
]


def cargar(db: Session) -> None:
    if db.query(ObraDB).first() is not None:
        return
    autores = [AutorDB(nombre=n, nacionalidad=nac) for n, nac in AUTORES]
    db.add_all(autores)
    db.flush()
    contador = 1
    for tipo, titulo, idx_autores, anio, categoria, propios, n_ejemplares in OBRAS:
        obra = ObraDB(tipo=tipo, titulo=titulo, anio=anio, categoria=categoria, **propios)
        obra.autores = [autores[i] for i in idx_autores]
        obra.actualizar_texto_busqueda()
        for _ in range(n_ejemplares):
            obra.ejemplares.append(EjemplarDB(codigo_barras=f"EJ-{contador:06d}",
                                              ubicacion=f"Sala {categoria}"))
            contador += 1
        db.add(obra)
    db.commit()
