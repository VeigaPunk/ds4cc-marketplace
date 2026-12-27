import {
  Client,
  type OAuthClientProvider,
  type OAuthDiscoveryState,
  type StoredOAuthClientInformation,
  type StoredOAuthTokens,
  StreamableHTTPClientTransport,
  UnauthorizedError,
} from "@modelcontextprotocol/client";
import type { Operation } from "./catalog";
import { UserError } from "./lib";

/** What is kept, sealed, about a connection to an MCP server. */
export interface McpSecret {
  headers?: Record<string, string>;
  client?: StoredOAuthClientInformation;
  tokens?: StoredOAuthTokens;
  verifier?: string;
  discovery?: OAuthDiscoveryState;
}

export class SignIn extends Error {
  constructor(public url: string) {
    super("Sign-in needed");
  }
}

/** Signs in to other MCP servers as this gateway. The gateway's own address is its client ID. */
class Identity implements OAuthClientProvider {
  redirect?: URL;
  constructor(
    private origin: string,
    readonly state: () => string,
    private secret: McpSecret,
    private save: (secret: McpSecret) => Promise<void>,
  ) {}
  get redirectUrl() {
    return `${this.origin}/connect/callback`;
  }
  get clientMetadataUrl() {
    return this.origin.startsWith("https://") ? `${this.origin}/client.json` : undefined;
  }
  get clientMetadata() {
    return clientMetadata(this.origin);
  }
  clientInformation = () => this.secret.client;
  tokens = () => this.secret.tokens;
  codeVerifier() {
    if (!this.secret.verifier) throw new UserError("This sign-in was not started here. Connect again.");
    return this.secret.verifier;
  }
  discoveryState = () => this.secret.discovery;
  saveClientInformation = (client: StoredOAuthClientInformation) => this.keep({ client });
  saveTokens = (tokens: StoredOAuthTokens) => this.keep({ tokens, verifier: undefined });
  saveCodeVerifier = (verifier: string) => this.keep({ verifier });
  saveDiscoveryState = (discovery: OAuthDiscoveryState) => this.keep({ discovery });
  invalidateCredentials = (scope: "all" | "client" | "tokens" | "verifier" | "discovery") =>
    this.keep(
      scope === "all"
        ? { client: undefined, tokens: undefined, verifier: undefined, discovery: undefined }
        : { [scope]: undefined },
    );
  redirectToAuthorization(url: URL) {
    if (url.protocol !== "https:") throw new UserError("The server asks to sign in on an address without https");
    this.redirect = url;
  }
  private keep(change: Partial<McpSecret>) {
    Object.assign(this.secret, change);
    return this.save(this.secret);
  }
}

export const clientMetadata = (origin: string) => ({
  client_name: "Allience Frontier Gateway",
  client_uri: origin,
  redirect_uris: [`${origin}/connect/callback`],
  grant_types: ["authorization_code", "refresh_token"],
  response_types: ["code"],
  token_endpoint_auth_method: "none",
  application_type: "web",
});

export interface Connection {
  url: string;
  origin: string;
  /** Makes the state of a new sign-in. */
  state: () => string;
  secret: McpSecret;
  save: (secret: McpSecret) => Promise<void>;
}

function transport(c: Connection) {
  const identity = new Identity(c.origin, c.state, c.secret, c.save);
  const options = c.secret.headers ? { requestInit: { headers: c.secret.headers } } : { authProvider: identity };
  return { identity, http: new StreamableHTTPClientTransport(new URL(c.url), options) };
}

async function session<T>(c: Connection, use: (client: Client) => Promise<T>): Promise<T> {
  const { identity, http } = transport(c);
  const client = new Client({ name: "allience-frontier-gateway", version: "0.1.0" }, { versionNegotiation: { mode: "auto" } });
  try {
    await client.connect(http);
    return await use(client);
  } catch (error) {
    if (identity.redirect) {
      // The address comes from the other server. The owner's browser is sent there, so it has to be a web page.
      if (identity.redirect.protocol !== "https:") throw new UserError("The server gave a sign-in address that is not https");
      throw new SignIn(identity.redirect.href);
    }
    if (error instanceof UnauthorizedError) throw new UserError("The server refused the credential. Connect it again.");
    throw error;
  } finally {
    await client.close().catch(() => {});
  }
}

export const listTools = (c: Connection): Promise<Operation[]> =>
  session(c, async (client) => {
    const { tools } = await client.listTools();
    return tools.map((tool) => ({
      id: tool.name,
      method: "tool",
      path: tool.name,
      title: (tool.description ?? tool.title ?? "").replace(/\s+/g, " ").slice(0, 600),
      read: tool.annotations?.readOnlyHint === true,
      schema: tool.inputSchema,
    }));
  });

export const callTool = (c: Connection, name: string, args: Record<string, unknown>) =>
  session(c, (client) => client.callTool({ name, arguments: args }, { timeout: 120_000 }));

export async function finishSignIn(c: Connection, callback: URLSearchParams): Promise<void> {
  await transport(c).http.finishAuth(callback);
}
