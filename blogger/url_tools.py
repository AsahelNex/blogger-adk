"""Herramientas seguras para validar y consultar URLs públicas."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener


ALLOWED_CONTENT_TYPES = (
    "text/",
    "application/json",
    "application/xml",
    "application/xhtml+xml",
)

MAX_RESPONSE_BYTES = 200_000


class URLVerifier:
    """Verifica si una URL HTTP/HTTPS apunta a una dirección pública segura."""

    def __call__(self, url: str) -> dict[str, Any]:
        """Valida una URL y devuelve verified, unverified o inconclusive."""
        normalized_url = url.strip()
        parsed = urlparse(normalized_url)

        if parsed.scheme not in {"http", "https"}:
            return {
                "status": "unverified",
                "url": normalized_url,
                "reason": "Solo se permiten URLs con esquema http o https.",
            }

        if not parsed.hostname:
            return {
                "status": "unverified",
                "url": normalized_url,
                "reason": "La URL no contiene un hostname válido.",
            }

        try:
            addresses = socket.getaddrinfo(
                parsed.hostname,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            return {
                "status": "inconclusive",
                "url": normalized_url,
                "reason": f"No fue posible resolver el hostname: {exc}.",
            }

        resolved_ips: set[str] = {
            address[4][0]
            for address in addresses
        }

        for raw_ip in resolved_ips:
            try:
                ip = ipaddress.ip_address(raw_ip)
            except ValueError:
                return {
                    "status": "inconclusive",
                    "url": normalized_url,
                    "reason": f"No fue posible interpretar la IP {raw_ip}.",
                }

            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return {
                    "status": "unverified",
                    "url": normalized_url,
                    "reason": (
                        "La URL resuelve a una dirección privada, local "
                        "o reservada."
                    ),
                    "resolved_ips": sorted(resolved_ips),
                }

        return {
            "status": "verified",
            "url": normalized_url,
            "reason": "La URL usa HTTP/HTTPS y resuelve a direcciones públicas.",
            "resolved_ips": sorted(resolved_ips),
        }


url_verifier = URLVerifier()


class NoRedirectHandler(HTTPRedirectHandler):
    """Impide que urllib siga redirecciones sin validarlas primero."""

    def redirect_request(
        self,
        req,
        fp,
        code,
        msg,
        headers,
        newurl,
    ):
        return None


def fetch_url(url: str) -> dict[str, Any]:
    """Valida y descarga contenido textual de una URL pública segura."""
    current_url = url.strip()
    opener = build_opener(NoRedirectHandler())
    max_redirects = 5

    for redirect_count in range(max_redirects + 1):
        verification = url_verifier(current_url)

        if verification["status"] != "verified":
            return verification

        request = Request(
            verification["url"],
            headers={
                "User-Agent": "blogger-adk-url-fetcher/1.0",
                "Accept": "text/*,application/json,application/xml",
            },
        )

        try:
            with opener.open(request, timeout=10) as response:
                content_type = (
                    response.headers.get_content_type()
                    if response.headers
                    else ""
                )

                if not any(
                    content_type.startswith(prefix)
                    for prefix in ALLOWED_CONTENT_TYPES
                ):
                    return {
                        "status": "inconclusive",
                        "url": current_url,
                        "http_status": response.status,
                        "content_type": content_type,
                        "reason": "La respuesta no contiene texto procesable.",
                    }

                raw_content = response.read(MAX_RESPONSE_BYTES + 1)
                truncated = len(raw_content) > MAX_RESPONSE_BYTES
                raw_content = raw_content[:MAX_RESPONSE_BYTES]

                charset = response.headers.get_content_charset() or "utf-8"
                content = raw_content.decode(charset, errors="replace")

                return {
                    "status": "verified",
                    "url": current_url,
                    "http_status": response.status,
                    "content_type": content_type,
                    "truncated": truncated,
                    "redirects_followed": redirect_count,
                    "content": content,
                }

        except HTTPError as exc:
            if exc.code in {301, 302, 303, 307, 308}:
                location = exc.headers.get("Location")

                if not location:
                    return {
                        "status": "inconclusive",
                        "url": current_url,
                        "http_status": exc.code,
                        "reason": "La redirección no incluyó una URL de destino.",
                    }

                if redirect_count >= max_redirects:
                    return {
                        "status": "inconclusive",
                        "url": current_url,
                        "http_status": exc.code,
                        "reason": "Se excedió el máximo de redirecciones.",
                    }

                current_url = urljoin(current_url, location)
                continue

            return {
                "status": "unverified",
                "url": current_url,
                "http_status": exc.code,
                "reason": f"El servidor respondió con HTTP {exc.code}.",
            }

        except (URLError, TimeoutError, OSError) as exc:
            return {
                "status": "inconclusive",
                "url": current_url,
                "reason": f"No fue posible consultar la URL: {exc}.",
            }

    return {
        "status": "inconclusive",
        "url": current_url,
        "reason": "No fue posible completar la consulta.",
    }

def verify_url(url: str) -> dict[str, Any]:
    """Valida si una URL HTTP/HTTPS apunta a una dirección pública segura."""
    return url_verifier(url)


# Conserva el nombre solicitado para la herramienta que verá el modelo.
verify_url.__name__ = "URLVerifier"
