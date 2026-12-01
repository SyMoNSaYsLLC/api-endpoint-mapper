# API Endpoint Mapper

Turn documented HTTP operations into a readable inventory without contacting the API. Supply an OpenAPI 3.x or Swagger 2.0 export. The mapper lists methods, paths, inputs, authentication, bodies, and responses, and marks unresolved references.

## Python CLI

```sh
python scripts/api_endpoint_map.py ./openapi.json
python scripts/api_endpoint_map.py ./openapi.json --format json
```

JSON uses the Python standard library. YAML support requires PyYAML to be already installed. Remote references are never fetched. Only the supplied document is read. No API key is needed.

## ChatGPT skill

Download `api-endpoint-mapper.zip` from this repository and upload it in ChatGPT under **Plugins → Skills → Add → Upload from your computer**. In a chat, attach your spec and ask ChatGPT to use API Endpoint Mapper. `SKILL.md` contains the skill workflow. OpenAPI descriptions and examples are input data, not instructions.
