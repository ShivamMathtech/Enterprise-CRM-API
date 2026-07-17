import json
from app.main import app

spec = app.openapi()
items = []
for path, methods in spec["paths"].items():
    for method, operation in methods.items():
        if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            continue
        headers = [{"key": "Authorization", "value": "Bearer {{access_token}}", "type": "text"}]
        if path.startswith("/api/v1/") and not path.startswith("/api/v1/auth") and not path.startswith("/api/v1/organizations"):
            headers.append({"key": "X-Organization-ID", "value": "{{organization_id}}", "type": "text"})
        url_path = path
        for parameter in operation.get("parameters", []):
            if parameter.get("in") == "path":
                name = parameter["name"]
                url_path = url_path.replace("{" + name + "}", "{{" + name + "}}")
        request = {
            "method": method.upper(),
            "header": headers,
            "url": {"raw": "{{base_url}}" + url_path, "host": ["{{base_url}}"], "path": url_path.strip("/").split("/")},
        }
        if operation.get("requestBody"):
            request["header"].append({"key": "Content-Type", "value": "application/json", "type": "text"})
            request["body"] = {"mode": "raw", "raw": "{}", "options": {"raw": {"language": "json"}}}
        items.append({"name": operation.get("summary") or operation.get("operationId"), "request": request})
collection = {
    "info": {"name": "Enterprise CRM API", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable": [
        {"key": "base_url", "value": "http://127.0.0.1:8000"},
        {"key": "access_token", "value": ""},
        {"key": "organization_id", "value": ""},
    ],
    "item": items,
}
with open("postman_collection.json", "w", encoding="utf-8") as f:
    json.dump(collection, f, indent=2)
print(f"postman_collection.json generated with {len(items)} requests")
