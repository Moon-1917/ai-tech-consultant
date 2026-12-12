import { GoogleGenAI, ApiError } from "@google/genai";
import { z } from "zod";
import { StructuredModel, Claude, callUsage } from "./clients.js";
import { Problem } from "./contracts.js";
import type { Model, ModelReply, Usage } from "./contracts.js";

export class Gemini extends StructuredModel {
  readonly model: string;
  private sdk: GoogleGenAI | null;
  constructor(
    private env: NodeJS.ProcessEnv = process.env,
    fetcher?: typeof fetch,
  ) {
    super();
    this.model =
      env.INBOX_MODEL?.trim() || env.GEMINI_MODEL?.trim() || "gemini-2.5-flash";
    const key = env.GEMINI_API_KEY?.trim() || env.GOOGLE_API_KEY?.trim();
    this.sdk = key
      ? new GoogleGenAI({
          apiKey: key,
          vertexai: false,
          httpOptions: {
            timeout: 60_000,
            retryOptions: { attempts: 3, initialDelay: 0.5, maxDelay: 8 },
            fetch: fetcher,
          },
        })
      : null;
  }
  protected async generate<T>(
    stage: string,
    system: string,
    input: unknown,
    shape: z.ZodType<T>,
  ): Promise<ModelReply<T>> {
    if (!this.sdk)
      throw new Problem(
        503,
        "Gemini is blocked. Configure GEMINI_API_KEY or GOOGLE_API_KEY on the inbox server.",
      );
    const start = Date.now();
    let usage: Usage | undefined;
    // The provider accepts a JSON Schema subset. Local validation retains all original bounds.
    const schema = JSON.parse(
      JSON.stringify(z.toJSONSchema(shape), (key, value) =>
        ["$schema", "minLength", "maxLength", "pattern"].includes(key)
          ? undefined
          : value,
      ),
    );
    try {
      const result = await this.sdk.models.generateContent({
        model: this.model,
        contents: JSON.stringify(input),
        config: {
          systemInstruction: system,
          responseMimeType: "application/json",
          responseJsonSchema: schema,
          maxOutputTokens: 4096,
        },
      });
      const u = result.usageMetadata;
      const output =
        u?.candidatesTokenCount == null
          ? null
          : u.candidatesTokenCount + (u.thoughtsTokenCount ?? 0);
      usage = callUsage(
        stage,
        result.modelVersion || this.model,
        start,
        this.env,
        u?.promptTokenCount ?? null,
        output,
        Boolean(u?.cachedContentTokenCount || u?.toolUsePromptTokenCount),
      );
      if (result.candidates?.[0]?.finishReason !== "STOP" || !result.text)
        throw new Problem(
          502,
          "Gemini blocked or truncated the structured result.",
        );
      let parsed: T;
      try {
        parsed = shape.parse(JSON.parse(result.text));
      } catch {
        throw new Problem(502, "Gemini returned an invalid structured result.");
      }
      if (u?.promptTokenCount == null || u.candidatesTokenCount == null)
        throw new Problem(502, "Gemini response lacks token usage.");
      return { value: parsed, usage };
    } catch (error) {
      usage ??= callUsage(stage, this.model, start, this.env);
      if (error instanceof Problem) {
        error.usage = usage;
        throw error;
      }
      if (error instanceof ApiError) {
        if ([401, 403].includes(error.status))
          throw new Problem(
            503,
            "Gemini access denied. Verify the API credential and model permissions.",
            usage,
          );
        if (error.status === 429)
          throw new Problem(
            429,
            "Gemini quota or rate limit reached. Retry after quota is available.",
            usage,
          );
      }
      throw new Problem(
        503,
        "Gemini request failed. Check model configuration, network and provider availability.",
        usage,
      );
    }
  }
}
export function configuredModel(env: NodeJS.ProcessEnv = process.env): Model {
  const provider = env.LLM_PROVIDER?.trim().toLowerCase() || "gemini";
  if (provider === "gemini") return new Gemini(env);
  if (provider === "anthropic") return new Claude(env);
  throw new Problem(503, "Set LLM_PROVIDER to gemini or anthropic.");
}
