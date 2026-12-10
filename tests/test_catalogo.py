"""Servicio de Catálogo: obras, ejemplares, búsqueda y permisos."""


def test_busqueda_publica_sin_tildes_y_por_autor(escenario):
    s = escenario
    autor = s.catalogo.post("/autores", headers=s.h_biblio, json={"nombre": "Gabriel García Márquez"}).json()
    s.catalogo.patch(f"/obras/{s.obra['id']}", headers=s.h_biblio, json={"autores_ids": [autor["id"]]})
    for texto in ("cien anos", "MARQUEZ", "978-84-376"):
        r = s.catalogo.get("/obras", params={"texto": texto})  # sin token: es pública
        assert r.status_code == 200 and [o["titulo"] for o in r.json()] == ["Cien años de soledad"], texto
    assert s.catalogo.get("/obras", params={"texto": "quijote"}).json() == []
    obra = s.catalogo.get("/obras").json()[0]
    assert obra["disponibles"] == 1 and obra["descripcion"].startswith("Libro:")


def test_crear_obra_requiere_personal(escenario):
    s = escenario
    datos = {"tipo": "revista", "titulo": "Muy Interesante", "issn": "1234-5678"}
    assert s.catalogo.post("/obras", json=datos).status_code == 401
    assert s.catalogo.post("/obras", headers=s.h_ana, json=datos).status_code == 403
    assert s.catalogo.post("/obras", headers=s.h_biblio, json=datos).status_code == 201


def test_campos_segun_tipo(escenario):
    s = escenario
    h = s.h_biblio
    assert s.catalogo.post("/obras", headers=h, json={"tipo": "libro", "titulo": "Sin ISBN"}).status_code == 422
    r = s.catalogo.post("/obras", headers=h, json={"tipo": "multimedia", "titulo": "X", "formato": "DVD",
                                                   "isbn": "978-0-00-000000-0"})
    assert r.status_code == 422
    r = s.catalogo.post("/obras", headers=h, json={"tipo": "libro", "titulo": "Repetido",
                                                   "isbn": s.obra["isbn"]})
    assert r.status_code == 409


def test_ejemplar_duplicado_y_estados(escenario):
    s = escenario
    h = s.h_biblio
    r = s.catalogo.post(f"/obras/{s.obra['id']}/ejemplares", headers=h, json={"codigo_barras": s.codigos[0]})
    assert r.status_code == 409
    codigo = s.codigos[0]
    assert s.catalogo.patch(f"/ejemplares/{codigo}/estado", headers=h,
                            json={"estado": "EN_REPARACION"}).status_code == 200
    r = s.catalogo.patch(f"/ejemplares/{codigo}/estado", headers=h, json={"estado": "PRESTADO"})
    assert r.status_code == 409  # de reparación no se puede prestar directamente


def test_estado_esperado_evita_dobles_prestamos(escenario):
    s = escenario
    url = f"/ejemplares/{s.codigos[0]}/estado"
    datos = {"estado": "PRESTADO", "estado_esperado": "DISPONIBLE"}
    assert s.catalogo.patch(url, headers=s.h_biblio, json=datos).status_code == 200
    assert s.catalogo.patch(url, headers=s.h_biblio, json=datos).status_code == 409


def test_retirar_obra(escenario):
    s = escenario
    s.prestamos.post("/prestamos", headers=s.h_biblio,
                     json={"num_socio": s.ana["num_socio"], "codigo_barras": s.codigos[0]})
    assert s.catalogo.delete(f"/obras/{s.obra['id']}", headers=s.h_biblio).status_code == 409
    otra, codigos = s.crear_libro(s.h_biblio, "Otro libro", "978-0-00-000001-1", ejemplares=2)
    assert s.catalogo.delete(f"/obras/{otra['id']}", headers=s.h_biblio).status_code == 204
    assert s.catalogo.get(f"/obras/{otra['id']}").status_code == 404
    assert s.estado_ejemplar(s.h_biblio, codigos[0]) == "BAJA"
