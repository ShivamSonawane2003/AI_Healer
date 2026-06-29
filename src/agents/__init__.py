"""
AI-Healer 3-agent selector self-healing pipeline.

Agent workflow:
  1. InvestigatorAgent — pure BeautifulSoup DOM analysis, no LLM
  2. HealerAgent       — local Mistral generates stable selector replacements
  3. ValidatorAgent    — BeautifulSoup CSS check + retry loop

Entry point: AgentPipeline.run()
"""

__all__: list[str] = []
