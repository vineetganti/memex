// Topic keys to the words shown on cards and in Saved's groups. A copy of TOPIC_LABELS in
// pipeline/src/memex/taxonomy.py: change both together.
export const TOPIC_LABELS: Record<string, string> = {
  "llm-internals": "LLM internals", "ai-research": "AI research", "ai-agents": "AI agents",
  "ml-infrastructure": "ML infrastructure", "distributed-systems": "distributed systems", databases: "databases",
  infrastructure: "infrastructure", performance: "performance", security: "security",
  languages: "programming languages", "engineering-at-scale": "engineering at scale", startups: "startups",
  "product-engineering": "product engineering", "indian-tech": "Indian tech", "indian-markets": "Indian markets",
  "global-macro": "the global economy", energy: "energy", "india-regulation": "Indian regulation",
  "tech-policy": "tech policy", "space-astronomy": "space", semiconductors: "chips", quantum: "quantum",
  "neuroscience-psychology": "the brain and behaviour", aerospace: "aerospace", defence: "defence",
  "learning-careers": "learning and careers",
};

export function topicLabel(key: string | undefined | null): string {
  if (!key) return "other";
  return TOPIC_LABELS[key] ?? key.replace(/-/g, " ");
}
