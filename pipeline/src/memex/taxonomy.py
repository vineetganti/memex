"""The owner's domains and their topics: the only subjects Memex collects.

The grading prompt lists them (summarize/prompts.py), the grading schema only accepts them (schemas.py), and later the
domain gate and the taste counters use them. After changing this list, run the tests and the model eval again
(evals/README.md)."""

DOMAINS: dict[str, tuple[str, dict[str, str]]] = {
    "ai": ("AI and LLMs", {
        "llm-internals": "how models are built, trained, served or made fast",
        "ai-research": "new AI techniques, results or papers",
        "ai-agents": "agents, tool use, orchestration and their evaluation",
        "ml-infrastructure": "training and serving platforms, GPUs, data pipelines for ML",
    }),
    "systems": ("Software and systems engineering", {
        "distributed-systems": "consistency, replication, scheduling, queues, failure behaviour",
        "databases": "storage engines, query processing, transactions, data systems",
        "infrastructure": "cloud, networking, Kubernetes, developer platforms",
        "performance": "making software fast or efficient, profiling, optimisation",
        "security": "security engineering, vulnerabilities, incidents",
        "languages": "programming languages, compilers, runtimes",
        "engineering-at-scale": "how large organisations build and run systems",
    }),
    "product": ("Startups and product engineering", {
        "startups": "founding, funding, growing a company",
        "product-engineering": "building and shipping products, product decisions",
        "indian-tech": "Indian technology companies and ecosystem",
    }),
    "markets": ("Markets and economy", {
        "indian-markets": "Indian stocks, companies, capital markets",
        "global-macro": "global economy, rates, trade",
        "energy": "energy markets and energy technology",
    }),
    "policy": ("Policy and regulation", {
        "india-regulation": "SEBI, RBI, NITI and Indian policy",
        "tech-policy": "law and policy about technology",
    }),
    "science": ("Science", {
        "space-astronomy": "space missions, astronomy, astrophysics",
        "semiconductors": "chips, lithography, fabrication",
        "quantum": "quantum computing and physics",
        "neuroscience-psychology": "brain, behaviour, cognition",
    }),
    "aerospace": ("Aerospace and defence", {
        "aerospace": "aircraft, launch, aviation industry",
        "defence": "military technology and defence industry",
    }),
    "self": ("Self-development", {
        "learning-careers": "learning, careers, how to work better",
    }),
}
DOMAIN_KEYS: tuple[str, ...] = (*DOMAINS, "none")  # "none" marks an article outside every domain; it never enters the pool
TOPIC_KEYS: tuple[str, ...] = tuple(t for _, topics in DOMAINS.values() for t in topics)
TOPIC_DOMAIN: dict[str, str] = {t: d for d, (_, topics) in DOMAINS.items() for t in topics}
