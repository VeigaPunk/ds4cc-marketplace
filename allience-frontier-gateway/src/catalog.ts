import { parse as parseYaml } from "yaml";
import { call, callJson, jsonBody, readLimited, UserError } from "./lib";

export type Kind = "mcp" | "openapi" | "graphql";

/** One thing that a service can do. */
export interface Operation {
  id: string;
  method: string;
  path: string;
  title: string;
  read: boolean;
  schema: unknown;
}

const METHODS = ["get", "head", "post", "put", "patch", "delete"];
const SPEC_LIMIT = 8_000_000; // a Worker has 128 MB, and a parsed description takes several times its size

export async function integrationsSearch(query: string, kind?: string) {
  const params = new URLSearchParams({ q: query, limit: "8", ...(kind ? { kind } : {}) });
  const { results } = await callJson("integrations.sh", `https://integrations.sh/api/search?${params}`);
  return (results as any[]).map((r) => ({
    domain: r.domain,
    description: r.description,
    surfaces: (r.surfaces ?? []).map((s: any) => ({ kind: s.kind, url: s.url, auth: s.auth })),
  }));
}

/** Follows a local reference, if the node is one. */
function follow(spec: any, node: any): any {
  if (typeof node?.$ref !== "string" || !node.$ref.startsWith("#/")) return node;
  return node.$ref
    .slice(2)
    .split("/")
    .reduce((at: any, key: string) => at?.[decodeURIComponent(key).replace(/~1/g, "/").replace(/~0/g, "~")], spec);
}

const NOISE = new Set(["example", "examples", "xml", "externalDocs"]);

/** Replaces references up to a depth, so that an operation explains itself. Null when that takes too many nodes. */
function expand(spec: any, root: any, maxDepth: number): any {
  let budget = 1500;
  const visit = (node: any, depth: number): any => {
    if (budget-- <= 0 || !node || typeof node !== "object") return node;
    if (Array.isArray(node)) return node.map((n) => visit(n, depth));
    if (typeof node.$ref === "string") {
      return depth === 0 ? { see: node.$ref.split("/").pop() } : visit(follow(spec, node), depth - 1);
    }
    const kept = Object.entries(node).filter(([key]) => !NOISE.has(key) && !key.startsWith("x-"));
    return Object.fromEntries(kept.map(([key, value]) => [key, visit(value, depth)]));
  };
  const result = visit(root, maxDepth);
  return budget > 0 && JSON.stringify(result ?? null).length < 8000 ? result : null;
}

const TOO_LONG = { note: "Too long to show. See the documentation of the service." };

const oneLine = (...parts: (string | undefined)[]) => (parts.find((p) => p?.trim()) ?? "").replace(/\s+/g, " ").trim().slice(0, 300);

export function openapi(spec: any): Operation[] {
  const operations: Operation[] = [];
  for (const [path, item] of Object.entries<any>(spec.paths ?? {})) {
    for (const method of METHODS) {
      const op = item?.[method];
      if (!op) continue;
      const parameters = [...(item.parameters ?? []), ...(op.parameters ?? [])].map((p) => {
        const { name, in: place, required, description, schema, type } = follow(spec, p) ?? {};
        return { name, in: place, required, description, schema: schema ?? { type } };
      });
      const content = follow(spec, op.requestBody)?.content ?? {};
      const type = content["application/json"] ? "application/json" : Object.keys(content)[0];
      const explain = (node: unknown) => expand(spec, node, 5) ?? expand(spec, node, 2) ?? expand(spec, node, 1) ?? TOO_LONG;
      operations.push({
        id: op.operationId ?? `${method.toUpperCase()} ${path}`,
        method: method.toUpperCase(),
        path,
        title: oneLine(op.summary, op.description),
        read: method === "get" || method === "head",
        schema: {
          parameters: explain(parameters),
          ...(type ? { body: { type, schema: explain(content[type].schema) } } : {}),
        },
      });
    }
  }
  return operations;
}

/** The base address in an OpenAPI or Swagger description. */
export function baseOf(spec: any, from: string): string {
  const declared = spec.host
    ? `${spec.schemes?.includes("https") === false ? "http" : "https"}://${spec.host}${spec.basePath ?? ""}`
    : (spec.servers?.[0]?.url ?? "");
  try {
    return new URL(declared, from).href.replace(/\/$/, "");
  } catch {
    return "";
  }
}

/** Google describes its APIs in its own format. Paths are made absolute from the host. */
export function discovery(doc: any): Operation[] {
  const operations: Operation[] = [];
  const walk = (node: any) => {
    for (const method of Object.values<any>(node.methods ?? {})) {
      const parameters = Object.entries<any>(method.parameters ?? {});
      operations.push({
        id: method.id,
        method: method.httpMethod,
        path: `/${doc.servicePath}${method.path}`.replace(/\{\+/g, "{"),
        title: oneLine(method.description),
        read: method.httpMethod === "GET",
        schema: {
          parameters: parameters.map(([name, p]) => ({
            name,
            in: p.location,
            required: p.required,
            description: p.description,
            type: p.type,
            values: p.enum,
            repeated: p.repeated,
          })),
          ...(method.request ? { body: { type: "application/json", schema: fields(doc, method.request.$ref) } } : {}),
        },
      });
    }
    Object.values(node.resources ?? {}).forEach(walk);
  };
  walk(doc);
  return operations;
}

const fields = (doc: any, name: string) =>
  Object.fromEntries(
    Object.entries<any>(doc.schemas?.[name]?.properties ?? {}).map(([key, p]) => [key, p.$ref ?? p.type ?? "object"]),
  );

const INTROSPECTION = `query { __schema { queryType { name } mutationType { name } types { name fields { name description
  type { ...T } args { name description type { ...T } } } } } }
fragment T on __Type { kind name ofType { kind name ofType { kind name ofType { kind name } } } }`;

const typeName = (t: any): string =>
  t.kind === "NON_NULL" ? `${typeName(t.ofType)}!` : t.kind === "LIST" ? `[${typeName(t.ofType)}]` : (t.name ?? "…");

export function graphql(schema: any): Operation[] {
  return (["query", "mutation"] as const).flatMap((kind) => {
    const root = schema.types.find((t: any) => t.name === schema[`${kind}Type`]?.name);
    return (root?.fields ?? []).map((field: any) => ({
      id: `${kind}.${field.name}`,
      method: kind,
      path: field.name,
      title: oneLine(field.description, field.name),
      read: kind === "query",
      schema: {
        returns: typeName(field.type),
        arguments: Object.fromEntries(field.args.map((a: any) => [a.name, typeName(a.type)])),
      },
    }));
  });
}

export async function introspect(url: string, headers: Record<string, string>): Promise<Operation[]> {
  const answer = await callJson("The GraphQL service", url, jsonBody({ query: INTROSPECTION }, headers));
  return answer.data?.__schema ? graphql(answer.data.__schema) : [];
}

export async function fetchSpec(url: string): Promise<any> {
  const response = await call("The API description", url, { redirect: "follow" });
  const bytes = await readLimited(response, SPEC_LIMIT);
  if (!bytes) throw new UserError("This API description is larger than 8 MB. Enter the base address, and leave the description empty.");
  const text = new TextDecoder().decode(bytes);
  try {
    return text.trimStart().startsWith("{") ? JSON.parse(text) : parseYaml(text, { maxAliasCount: 100 });
  } catch {
    throw new UserError("This address does not hold an OpenAPI description");
  }
}

/** Finds a `mutation` or `subscription`, ignoring comments and strings. When unsure it says that the document writes. */
export const graphqlWrites = (document: string): boolean =>
  /\b(mutation|subscription)\b/.test(document.replace(/"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|#.*/g, " "));

export interface CallArguments {
  path?: Record<string, string | number>;
  query?: Record<string, unknown>;
  headers?: Record<string, string>;
  body?: unknown;
}

/** Builds the address of a request. It never leaves the host, or the base path, that the credential belongs to. */
export function address(base: string, path: string, args: CallArguments): URL {
  const filled = path.replace(/\{([^}]+)\}/g, (_, name: string) => {
    const value = args.path?.[name];
    if (value === undefined || value === "") throw new UserError(`Missing path parameter: ${name}`);
    return encodeURIComponent(String(value));
  });
  const root = new URL(base);
  const prefix = root.pathname.replace(/\/$/, "");
  const url = new URL(`${root.origin}${prefix}${filled.startsWith("/") ? "" : "/"}${filled}`);
  // URL() resolves "..", also when it is written as %2e%2e.
  if (url.origin !== root.origin || !(`${url.pathname}/`.startsWith(`${prefix}/`))) throw new UserError("The path leaves the service");
  for (const [name, value] of Object.entries(args.query ?? {})) {
    for (const one of Array.isArray(value) ? value : [value]) {
      if (one !== undefined && one !== null) url.searchParams.append(name, typeof one === "object" ? JSON.stringify(one) : String(one));
    }
  }
  return url;
}

const RESERVED = /^(authorization|cookie|host|content-length|proxy-.*|x-http-method.*|x-method-override)$/i;

export function safeHeaders(headers: Record<string, string> = {}, own: Record<string, string> = {}): Record<string, string> {
  const taken = new Set(Object.keys(own).map((name) => name.toLowerCase()));
  for (const name of Object.keys(headers)) {
    if (RESERVED.test(name) || taken.has(name.toLowerCase())) throw new UserError(`The header ${name} cannot be set`);
  }
  return headers;
}

/** Best matches for the words, by where they occur. */
export function rank<T extends { id: string; title: string; path: string }>(operations: T[], query: string, limit: number): T[] {
  const words = query.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  return operations
    .map((op) => {
      const id = `${op.id} ${op.path}`.toLowerCase();
      const title = op.title.toLowerCase();
      const score = words.reduce((sum, w) => sum + (id.includes(w) ? 3 : 0) + (title.includes(w) ? 2 : 0), 0);
      return { op, score };
    })
    .filter(({ score }) => score > 0 || words.length === 0)
    .sort((a, b) => b.score - a.score || a.op.id.length - b.op.id.length || a.op.id.localeCompare(b.op.id))
    .slice(0, limit)
    .map(({ op }) => op);
}
