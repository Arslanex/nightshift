"""Olay yüzeyi: mesaj kuyruğundan (Kafka, RabbitMQ, Redis stream) gelen olaylar. Bir olay N dinleyiciye gider; iş (job) tek hedefe."""

from .app import dispatch

__all__ = ["dispatch"]
