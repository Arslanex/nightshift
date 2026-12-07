INDEXES: dict[str, list[dict]] = {
    "downloads": [{"keys": ["url", "status"]}],
    "media": [{"keys": ["created_at"]}],
    "jobs": [{"keys": ["kind", "lease_until"]}],
}
