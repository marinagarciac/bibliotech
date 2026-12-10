"""Envío de correos.

EnviadorCorreo es abstracta y tiene dos implementaciones:
  - EnviadorSMTP: envía de verdad usando un servidor SMTP (variables SMTP_*).
  - EnviadorSimulado: no envía nada, solo lo deja en el log. Es el que se usa
    si no hay servidor configurado (desarrollo, pruebas, la demo de clase).
El resto del servicio no sabe cuál está usando (polimorfismo).
"""

from __future__ import annotations

import logging
import os
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

log = logging.getLogger("notificaciones")


class EnviadorCorreo(ABC):
    nombre = "abstracto"

    @abstractmethod
    def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> None:
        """Envía el correo o lanza una excepción si no se puede."""


class EnviadorSimulado(EnviadorCorreo):
    nombre = "simulado"

    def __init__(self) -> None:
        self.enviados: list[tuple[str, str, str]] = []

    def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> None:
        self.enviados.append((destinatario, asunto, cuerpo))
        log.info("[correo simulado] Para: %s | %s", destinatario, asunto)


class EnviadorSMTP(EnviadorCorreo):
    nombre = "smtp"

    def __init__(self, host: str, puerto: int, usuario: str | None, password: str | None,
                 remitente: str, usar_tls: bool = True) -> None:
        self.host, self.puerto = host, puerto
        self.usuario, self.password = usuario, password
        self.remitente, self.usar_tls = remitente, usar_tls

    def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.remitente, destinatario, asunto
        msg.set_content(cuerpo)
        with smtplib.SMTP(self.host, self.puerto, timeout=10) as smtp:
            if self.usar_tls:
                smtp.starttls()
            if self.usuario:
                smtp.login(self.usuario, self.password or "")
            smtp.send_message(msg)


def crear_enviador() -> EnviadorCorreo:
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        return EnviadorSimulado()
    return EnviadorSMTP(
        host=host,
        puerto=int(os.getenv("SMTP_PORT", "587")),
        usuario=os.getenv("SMTP_USER") or None,
        password=os.getenv("SMTP_PASSWORD") or None,
        remitente=os.getenv("SMTP_FROM", "BiblioTech <no-responder@bibliotech.local>"),
        usar_tls=os.getenv("SMTP_TLS", "true").lower() != "false",
    )
