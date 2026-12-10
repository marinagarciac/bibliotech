"""Biblioteca y Catálogo.

- Biblioteca ◆── Catalogo (composición): el catálogo se crea dentro de la
  biblioteca y solo existe con ella.
- Catalogo ◇── Obra (agregación): retirar una obra del catálogo no la destruye.
- Biblioteca ◇── Usuario (agregación): la biblioteca da de alta a socios y empleados.
"""

from __future__ import annotations

from datetime import date

from .errores import ConflictoError, NoEncontradoError
from .obra import Obra
from .usuario import Socio, Usuario


class Catalogo:
    def __init__(self) -> None:
        self.__obras: list[Obra] = []

    @property
    def obras(self) -> list[Obra]:
        return list(self.__obras)

    def añadir_obra(self, obra: Obra) -> None:
        if obra in self.__obras:
            raise ConflictoError("La obra ya está en el catálogo")
        self.__obras.append(obra)

    def retirar_obra(self, id_obra: int) -> Obra:
        obra = self.obtener_obra(id_obra)
        self.__obras.remove(obra)
        return obra  # la obra sigue existiendo (agregación)

    def obtener_obra(self, id_obra: int) -> Obra:
        for obra in self.__obras:
            if obra.id == id_obra:
                return obra
        raise NoEncontradoError(f"No hay ninguna obra con id {id_obra}")

    def buscar(self, texto: str = "", categoria: str | None = None) -> list[Obra]:
        """Busca por título, autor o ISBN/ISSN (sin distinguir mayúsculas) y categoría."""
        texto = (texto or "").strip().lower()
        resultado = []
        for obra in self.__obras:
            if categoria and (obra.categoria or "").lower() != categoria.lower():
                continue
            if texto:
                campos = [obra.titulo] + [a.nombre for a in obra.autores]
                campos += [getattr(obra, "isbn", ""), getattr(obra, "issn", "")]
                if not any(texto in (c or "").lower() for c in campos):
                    continue
            resultado.append(obra)
        return resultado


class Biblioteca:
    def __init__(self, nombre: str, direccion: str = "") -> None:
        self.__nombre = nombre
        self.__direccion = direccion
        self.__catalogo = Catalogo()  # composición: lo crea la propia biblioteca
        self.__usuarios: list[Usuario] = []

    @property
    def nombre(self) -> str:
        return self.__nombre

    @property
    def direccion(self) -> str:
        return self.__direccion

    @property
    def catalogo(self) -> Catalogo:
        return self.__catalogo

    @property
    def usuarios(self) -> list[Usuario]:
        return list(self.__usuarios)

    def alta_usuario(self, usuario: Usuario) -> None:
        if any(u.email == usuario.email for u in self.__usuarios):
            raise ConflictoError(f"Ya existe un usuario con el email '{usuario.email}'")
        self.__usuarios.append(usuario)

    def alta_socio(self, socio: Socio) -> None:
        self.alta_usuario(socio)

    def buscar_socio(self, num_socio: str) -> Socio:
        for u in self.__usuarios:
            if isinstance(u, Socio) and u.num_socio == num_socio:
                return u
        raise NoEncontradoError(f"No existe el socio {num_socio}")

    def prestamos_vencidos(self, hoy: date | None = None) -> list:
        vencidos = []
        for u in self.__usuarios:
            if isinstance(u, Socio):
                vencidos += [p for p in u.prestamos_activos() if p.esta_vencido(hoy)]
        return vencidos
