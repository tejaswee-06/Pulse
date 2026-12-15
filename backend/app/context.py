"""Application context shared by routes, background tasks and CLI jobs."""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy.orm import Session, sessionmaker

from .config import PAYTM_HOSTS, Settings
from .integrations.paytm.client import PaytmClient, PaytmCredentials
from .models import MerchantPaytmConnection
from .services.events import EventBroker

ClientFactory = Callable[[MerchantPaytmConnection], PaytmClient]


class SecretUnavailable(RuntimeError):
    pass


def resolve_secret(reference: str) -> str:
    """``env:NAME`` -> value of the environment variable. The DB only stores the reference."""
    scheme, _, name = reference.partition(":")
    if scheme != "env" or not name:
        raise SecretUnavailable("unsupported secret reference scheme")
    value = os.environ.get(name, "").strip()
    if not value:
        raise SecretUnavailable(f"secret {name} is not set")
    return value


def default_client_factory(settings: Settings) -> ClientFactory:
    def make(conn: MerchantPaytmConnection) -> PaytmClient:
        creds = PaytmCredentials(mid=conn.mid, merchant_key=resolve_secret(conn.secret_reference),
                                 website_name=conn.website_name, host=PAYTM_HOSTS[conn.environment])
        return PaytmClient(creds, timeout=settings.http_timeout_seconds)
    return make


@dataclass
class AppContext:
    settings: Settings
    session_factory: sessionmaker[Session]
    client_factory: ClientFactory
    broker: EventBroker = field(default_factory=EventBroker)
