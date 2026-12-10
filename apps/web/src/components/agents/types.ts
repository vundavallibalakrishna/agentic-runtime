export type Definition = {
  persona?: { displayName?: string; greeting?: string };
  instructions?: string;
  starterPrompts?: string[];
  model?: { alias?: string; fastAlias?: string };
  tools?: {
    server?: string;
    version?: string;
    include?: string[];
    overrides?: Record<
      string,
      {
        timeoutS?: number;
        maxOutputBytes?: number;
        maxFileBytes?: number;
        network?: boolean;
        allowHosts?: string[];
        rowLimit?: number;
        schemas?: string[];
        tables?: string[];
      }
    >;
  }[];
  output?: { jsonSchema?: Record<string, unknown>; maxWords?: number | null };
  skills?: string[];
  knowledge?: { collections?: string[] };
  channels?: { public?: boolean; [channel: string]: boolean | undefined };
  subagents?: {
    allowed?: string[];
    maxDepth?: number;
    maxParallel?: number;
    allowSelfClone?: boolean;
    childTimeoutS?: number;
    maxCalls?: number;
  };
  human?: { enabled?: boolean };
  contract?: {
    description?: string;
    inputSchema?: Record<string, unknown>;
    outputSchema?: Record<string, unknown>;
  };
  budget?: {
    maxSteps?: number;
    maxTokens?: number;
    maxCostMicros?: number;
    maxWallClockS?: number;
    maxToolCalls?: number;
  };
};

export type AgentSummary = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  greeting?: string;
  status?: string;
  visibility?: string;
  /** A built-in agent has no owner, so the name is null. */
  owner?: { displayName?: string | null };
  publishedVersion?: number | null;
  draftVersion?: number | null;
  favourite?: boolean;
  starterPrompts?: string[];
  builtin?: boolean;
  etag?: string;
  canEdit?: boolean;
  disabled?: boolean;
  /** A template is copied by people to start their own agent; it is never run itself. */
  isTemplate?: boolean;
};

export type AgentDetail = AgentSummary & {
  draft?: { id?: string; definition?: Definition; version?: number; etag?: string } | null;
  published?: { id?: string; definition?: Definition; version?: number } | null;
};

export type ValidationReport = {
  valid?: boolean;
  errors?: { msg?: string; type?: string }[];
  warnings?: { msg?: string; type?: string }[];
};

/** One tool the reasoning model suggests for an agent's instructions. */
export type SuggestedTool = {
  /** The qualified name, such as `documents.diff`. */
  name: string;
  server: string;
  tool: string;
  title?: string;
  description?: string;
  riskClass?: string;
  writes?: boolean;
  needsApproval?: boolean;
  /** The connector the tool belongs to, or null for a built-in tool. */
  connector?: string | null;
  reason?: string;
};

export type SuggestedConnector = {
  slug: string;
  name: string;
  connected: boolean;
  connectPath: string;
  tools: string[];
};

export type SuggestedItem = {
  slug: string;
  name: string;
  description?: string;
  reason?: string;
};

/** The answer of `POST /api/v1/agents:suggest-setup`. */
export type SetupSuggestion = {
  tools: SuggestedTool[];
  connectors: SuggestedConnector[];
  skills: SuggestedItem[];
  collections: SuggestedItem[];
  missing: string[];
  bindings: { server: string; version: string; include: string[] }[];
};

/** What a person ticked in the suggestions and asked to add. */
export type SetupSelection = {
  tools: { name: string; server: string; tool: string }[];
  skills: string[];
  collections: string[];
};
