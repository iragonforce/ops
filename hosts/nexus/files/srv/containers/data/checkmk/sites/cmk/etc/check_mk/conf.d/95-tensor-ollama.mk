# Check Ollama from the Nexus Checkmk runtime without submitting inference.
active_checks.setdefault("httpv2", [])
active_checks["httpv2"].insert(0, {
    "id": "d7d3448d-c426-462d-8ef7-aee60bdcb579",
    "condition": {"host_name": ["tensor"]},
    "value": {
        "endpoints": [{
            "service_name": {"prefix": "none", "name": "Ollama API"},
            "url": "http://192.168.1.3:11434/api/tags",
        }],
        "standard_settings": {
            "connection": {"method": ("get", None), "timeout": 5},
            "server_response": {"expected": [200]},
        },
    },
})

# Only problem and recovery transitions are eligible for the internal rule.
for attribute, value in (("notifications_enabled", 1), ("notification_options", "w,c,u,r")):
    extra_service_conf.setdefault(attribute, [])
    extra_service_conf[attribute].insert(0, {
        "value": value,
        "condition": {"host_name": ["tensor"], "service_description": ["^Ollama API$"]},
    })
