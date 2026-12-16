# Aftercart Postman collection

Import `Aftercart.postman_collection.json` into Postman and select the environment
with `BASE_URL`, `COGNITO_DOMAIN_URL`, and `COGNITO_CLIENT_ID`.

The collection uses Cognito authorization code with PKCE. In the collection's
Authorization tab, select **Get New Access Token**, sign in, then **Use Token**.
Public requests inherit this authorization. Health checks require no token.

Set the collection variables `order_id` and `item_id` from an owned order before
using order and preview requests. Set `preview_id` from an eligible preview and
`action_request_id` from a successful confirmation. Choose a new
`idempotency_key` for each *new* confirmation, and retain that key when retrying
the same confirmation.

The `Internal (future MCP)` folder requires a separate Cognito M2M access token
and a short-lived customer delegation. The user access token from the collection
does not authorize those requests. Those routes fail closed until internal
authentication is configured.

Importing the file creates a new Postman collection. To keep your existing
collection, move the imported folders into it and configure OAuth on that
collection's Authorization tab so the requests can inherit it.
