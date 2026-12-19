"""
Bu yüzeye özel bağımlılıklar (FastAPI Depends). Teknik parça çekirdekten gelir (security), feature kuralı burada
servisle uygulanır.
"""

from fastapi import Depends, Request

from app.bootstrap import Container
from app.core.actor import Actor
from app.interface.http.deps import container
from app.interface.http.security.bearer import bearer


def caller(request: Request, c: Container = Depends(container)) -> Actor:
    """Jetonu kimlik servisine verir; kiracı doğrulanmış aktörden gelir."""
    who = c.identity.authenticate(bearer(request.headers.get("authorization")) or "")
    return Actor(id=who.id, tenant_id=who.tenant_id, roles=frozenset(who.roles))
