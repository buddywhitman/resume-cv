import re
from typing import Dict, Any, Tuple

# ---------------------------------------------------------------------------
# PLUGGABLE SECTOR ADAPTERS ENGINE
# Supported domains: "tech", "finance", "life_sciences", "business"
# ---------------------------------------------------------------------------

class BaseSectorAdapter:
    domain_id = "generic"
    domain_name = "Generic Domain"

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        raise NotImplementedError

class TechAdapter(BaseSectorAdapter):
    domain_id = "tech"
    domain_name = "Technology & Systems"

    ROLE_NOUNS = re.compile(
        r"\b(engineer|developer|programmer|swe|sde|intern|co-op|placement|trainee|apprentice|analyst|associate|scientist|architect|founding)\b",
        re.IGNORECASE,
    )
    ROLE_KEYWORDS = re.compile(
        r"\b(software|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|verilog|robotics)\b",
        re.IGNORECASE,
    )
    ROLE_EXCLUDES = re.compile(
        r"\b(senior|staff|principal|lead|director|manager|vp|vice\s+president|head\s+of|chief|recruiter|hr|legal|accounting|content|copywriter|sales)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if self.ROLE_EXCLUDES.search(title):
            return False, ""
        if not self.ROLE_NOUNS.search(title):
            return False, ""
        
        is_intern = "intern" in title.lower() or "internship" in title.lower() or "co-op" in title.lower()
        is_founding = "founding" in title.lower()
        
        rtype = "internship" if is_intern else ("founding_engineer" if is_founding else "new_grad")
        return True, rtype


class FinanceQuantAdapter(BaseSectorAdapter):
    domain_id = "finance"
    domain_name = "Quantitative Finance, HFT & PE"

    ROLE_NOUNS = re.compile(
        r"\b(trader|quant|researcher|analyst|associate|developer|engineer|strategist|portfolio\s+manager|risk|intern|co-op|fellow)\b",
        re.IGNORECASE,
    )
    ROLE_KEYWORDS = re.compile(
        r"\b(quantitative|quant|hft|high\s+frequency|trading|market\s+maker|derivatives|fixed\s+income|equities|options|futures|risk|portfolio|investment|capital|private\s+equity|m&a|valuation)\b",
        re.IGNORECASE,
    )
    ROLE_EXCLUDES = re.compile(
        r"\b(managing\s+director|partner|head\s+of|chief|vp|vice\s+president|senior\s+director|compliance\s+officer|hr|payroll)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if self.ROLE_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.ROLE_KEYWORDS.search(title)):
            return False, ""

        is_intern = "intern" in title.lower() or "internship" in title.lower() or "summer" in title.lower()
        rtype = "internship" if is_intern else "new_grad"
        return True, rtype


class LifeSciencesAdapter(BaseSectorAdapter):
    domain_id = "life_sciences"
    domain_name = "Medical, Life Sciences & Pharma"

    ROLE_NOUNS = re.compile(
        r"\b(scientist|researcher|analyst|associate|engineer|biologist|chemist|clinician|fellow|intern|trainee|specialist)\b",
        re.IGNORECASE,
    )
    ROLE_KEYWORDS = re.compile(
        r"\b(bioinformatics|computational\s+biology|genomics|clinical|medical|pharma|biotech|drug\0discovery|assay|pathology|oncology|epidemiology|biostatistician|molecular)\b",
        re.IGNORECASE,
    )
    ROLE_EXCLUDES = re.compile(
        r"\b(chief\s+medical\s+officer|lab\s+director|head\s+of|vice\s+president|vp|senior\s+director)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if self.ROLE_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.ROLE_KEYWORDS.search(title)):
            return False, ""

        is_intern = "intern" in title.lower() or "internship" in title.lower()
        rtype = "internship" if is_intern else "new_grad"
        return True, rtype


class BusinessSalesAdapter(BaseSectorAdapter):
    domain_id = "business"
    domain_name = "Business, Growth & Marketing"

    ROLE_NOUNS = re.compile(
        r"\b(analyst|associate|manager|specialist|lead|coordinator|intern|fellow|consultant)\b",
        re.IGNORECASE,
    )
    ROLE_KEYWORDS = re.compile(
        r"\b(growth|business\s+ops|operations|product\s+marketing|growth\s+marketing|account\s+executive|sales\s+engineering|strategy|business\s+development|revops)\b",
        re.IGNORECASE,
    )
    ROLE_EXCLUDES = re.compile(
        r"\b(chief|vp|vice\s+president|head\s+of|director|global\s+head)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if self.ROLE_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.ROLE_KEYWORDS.search(title)):
            return False, ""

        is_intern = "intern" in title.lower() or "internship" in title.lower()
        rtype = "internship" if is_intern else "new_grad"
        return True, rtype


SECTOR_ADAPTERS: Dict[str, BaseSectorAdapter] = {
    "tech": TechAdapter(),
    "finance": FinanceQuantAdapter(),
    "life_sciences": LifeSciencesAdapter(),
    "business": BusinessSalesAdapter(),
}

def get_sector_adapter(domain: str) -> BaseSectorAdapter:
    return SECTOR_ADAPTERS.get(domain.lower(), SECTOR_ADAPTERS["tech"])

def is_role_eligible_for_domain(title: str, description: str = "", domain: str = "tech") -> Tuple[bool, str]:
    adapter = get_sector_adapter(domain)
    return adapter.is_eligible(title, description)
