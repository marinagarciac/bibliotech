"""Mide el tiempo de la búsqueda del catálogo con un fondo grande (RNF-04).

Crea una base de datos temporal con 25.000 obras y 50.000 ejemplares y lanza
varias búsquedas contra GET /obras midiendo cuánto tarda cada una.

    python scripts/benchmark_busqueda.py
"""

import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

N_OBRAS = 25_000
N_EJEMPLARES = 50_000

ruta_bd = Path(tempfile.mkdtemp()) / "benchmark.db"
os.environ.update({"CATALOGO_DATABASE_URL": f"sqlite:///{ruta_bd}", "CARGAR_DATOS_EJEMPLO": "false",
                   "SECRET_KEY": "benchmark"})

from fastapi.testclient import TestClient  # noqa: E402

from catalogo_service.database import SessionLocal  # noqa: E402
from catalogo_service.main import app  # noqa: E402
from catalogo_service.models import AutorDB, EjemplarDB, ObraDB, normalizar  # noqa: E402

PALABRAS = ("historia jardín sombra mar ciudad noche río viaje tiempo memoria casa luz camino "
            "silencio bosque invierno verano guerra amor ciencia música piedra fuego agua").split()
CATEGORIAS = ["Novela", "Ensayo", "Poesía", "Historia", "Ciencia", "Infantil", "Arte", "Informática"]
ESTADOS = ["DISPONIBLE"] * 6 + ["PRESTADO"] * 3 + ["RESERVADO"]


def poblar():
    random.seed(42)
    t0 = time.perf_counter()
    with SessionLocal() as db:
        autores = [AutorDB(nombre=f"Autor {i} {random.choice(PALABRAS).title()}") for i in range(2_000)]
        db.add_all(autores)
        db.flush()
        nombres = {a.id: a.nombre for a in autores}
        obras = []
        for i in range(N_OBRAS):
            titulo = " ".join(random.choice(PALABRAS) for _ in range(3)).capitalize() + f" {i}"
            autor = random.choice(autores)
            isbn = f"978-84-{i:06d}-0"
            obras.append({"id": i + 1, "tipo": "libro", "titulo": titulo, "isbn": isbn,
                          "categoria": random.choice(CATEGORIAS), "retirada": False,
                          "texto_busqueda": normalizar(f"{titulo} | {isbn} | {nombres[autor.id]}")})
        db.bulk_insert_mappings(ObraDB, obras)
        db.execute(ObraDB.autores.property.secondary.insert(),
                   [{"obra_id": o["id"], "autor_id": random.choice(autores).id} for o in obras])
        db.bulk_insert_mappings(EjemplarDB, [
            {"codigo_barras": f"EJ-{i:07d}", "obra_id": (i % N_OBRAS) + 1, "estado": random.choice(ESTADOS)}
            for i in range(N_EJEMPLARES)])
        db.commit()
    print(f"Base de datos creada: {N_OBRAS:,} obras y {N_EJEMPLARES:,} ejemplares "
          f"({time.perf_counter() - t0:.1f} s)\n".replace(",", "."))


def medir(cliente, params, repeticiones=15):
    tiempos = []
    for _ in range(repeticiones):
        t0 = time.perf_counter()
        r = cliente.get("/obras", params=params)
        tiempos.append((time.perf_counter() - t0) * 1000)
        assert r.status_code == 200
    return statistics.median(tiempos), max(tiempos), len(r.json())


def main():
    poblar()
    casos = [
        ("Título (una palabra)", {"texto": "memoria"}),
        ("Título (dos palabras, sin tildes)", {"texto": "jardin sombra"}),
        ("Autor", {"texto": "autor 1234"}),
        ("ISBN exacto", {"texto": "978-84-012345"}),
        ("Categoría", {"categoria": "Ensayo"}),
        ("Texto + solo disponibles", {"texto": "ciudad", "solo_disponibles": True}),
        ("Sin resultados", {"texto": "zzzzzz"}),
    ]
    with TestClient(app) as c:
        print(f"{'Búsqueda':38} {'mediana':>9} {'máximo':>9} {'resultados':>11}")
        peor = 0.0
        for nombre, params in casos:
            mediana, maximo, n = medir(c, params)
            peor = max(peor, maximo)
            print(f"{nombre:38} {mediana:7.1f} ms {maximo:7.1f} ms {n:>11}")
    print(f"\nPeor tiempo: {peor:.1f} ms -> {'CUMPLE' if peor < 1000 else 'NO CUMPLE'} el RNF-04 (< 1 s)")


if __name__ == "__main__":
    main()
