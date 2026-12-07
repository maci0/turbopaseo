# ajv

`ajv` and `ajv-formats` in the native daemon. The MCP SDK imports both in `validation/ajv-provider.js` at module load
and constructs ajv only without a supplied `jsonSchemaValidator`. Native builds pass `interpretingMcpJsonSchemaValidator` from
`packages/server/src/server/agent/json-schema-validator.ts` to every MCP server and client
Paseo creates, so constructing either stand-in throws. Its results equal the SDK's ajv
validator's for the cases in `json-schema-validator.test.ts`.
