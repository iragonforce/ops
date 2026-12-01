# Scope the existing read-only Checkmk user to this service.
define_contactgroups["ollama-api-evidence"] = "Tensor Ollama API evidence"
contacts["nexus-api"]["contactgroups"] = [
    *contacts["nexus-api"].get("contactgroups", []),
    "ollama-api-evidence",
]
service_contactgroups.append({
    "value": "ollama-api-evidence",
    "condition": {"host_name": ["tensor"], "service_description": ["^Ollama API$"]},
})

# Keep the existing delivery rules intact for every other object.
define_servicegroups["ollama-api-internal"] = "Tensor Ollama internal delivery only"
service_groups.append({
    "value": "ollama-api-internal",
    "condition": {"host_name": ["tensor"], "service_description": ["^Ollama API$"]},
})
for rule in notification_rules:
    rule["match_exclude_servicegroups"] = [
        *rule.get("match_exclude_servicegroups", []),
        "ollama-api-internal",
    ]

notification_rules.append({
    "rule_id": "2fa0e285-b4ea-4e37-b575-e01bd9d94b83",
    "description": "Tensor Ollama API to internal n8n only",
    "allow_disable": False,
    "disabled": False,
    "match_hosts": ["tensor"],
    "match_services": ["^Ollama API$"],
    "match_service_event": ["?w", "?c", "?u", "?r"],
    "contact_users": ["nexus-api"],
    "notify_plugin": (
        "slack",
        {"webhook_url": "http://172.16.11.18:30109/webhook/tensor-ollama-enrichment"},
    ),
})
