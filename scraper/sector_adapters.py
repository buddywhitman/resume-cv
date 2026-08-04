import re
from typing import Dict, Any, Tuple, List

# ---------------------------------------------------------------------------
# UNIVERSAL OFF-CAMPUS PLUGGABLE SECTOR ADAPTERS ENGINE
# Comprehensive Industry Domain Adapters for Global Early-Career Candidates
# ---------------------------------------------------------------------------

class BaseSectorAdapter:
    domain_id = "generic"
    domain_name = "Generic Domain"

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        raise NotImplementedError

# Common Experience & Seniority Filters (Standard across all sectors)
SENIOR_EXCLUDES = re.compile(
    r"\b("
    r"senior|staff|principal|lead|director|manager|vp|vice\s+president|head\s+of|chief|"
    r"managing\s+director|partner|global\s+head|10\+?\s*years?|8\+?\s*years?|executive"
    r")\b",
    re.IGNORECASE,
)

INTERN_KEYWORDS = re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer|fellow)\b", re.IGNORECASE)
FOUNDING_KEYWORDS = re.compile(r"\b(founding)\b", re.IGNORECASE)


# 1. Technology & Systems
class TechAdapter(BaseSectorAdapter):
    domain_id = "tech"
    domain_name = "Technology, AI & Systems"

    ROLE_NOUNS = re.compile(
        r"\b(engineer|developer|programmer|swe|sde|intern|co-op|trainee|apprentice|analyst|associate|scientist|architect|founding)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(software|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|verilog|robotics)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""
        
        rtype = "internship" if INTERN_KEYWORDS.search(title) else ("founding_engineer" if FOUNDING_KEYWORDS.search(title) else "new_grad")
        return True, rtype


# 2. Quantitative Finance, PE & Banking
class FinanceQuantAdapter(BaseSectorAdapter):
    domain_id = "finance"
    domain_name = "Quant Finance, HFT, PE & Investment Banking"

    ROLE_NOUNS = re.compile(
        r"\b(trader|quant|researcher|analyst|associate|developer|engineer|strategist|portfolio\s+manager|risk|intern|co-op|fellow)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(quantitative|quant|hft|high\s+frequency|trading|market\s+maker|derivatives|fixed\s+income|equities|options|futures|risk|portfolio|investment|capital|private\s+equity|m&a|valuation|investment\s+banking|equity\s+research)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 3. Medical, Life Sciences & Pharma
class LifeSciencesAdapter(BaseSectorAdapter):
    domain_id = "life_sciences"
    domain_name = "Medical, Life Sciences & Pharma"

    ROLE_NOUNS = re.compile(
        r"\b(scientist|researcher|analyst|associate|engineer|biologist|chemist|clinician|fellow|intern|trainee|specialist|technician)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(bioinformatics|computational\s+biology|genomics|clinical|medical|pharma|biotech|drug\s+discovery|assay|pathology|oncology|epidemiology|biostatistician|molecular|microbiology|regulatory\s+affairs)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 4. Law, Policy & Compliance
class LawPolicyAdapter(BaseSectorAdapter):
    domain_id = "law_policy"
    domain_name = "Law, Public Policy & Compliance"

    ROLE_NOUNS = re.compile(
        r"\b(paralegal|analyst|associate|intern|fellow|assistant|specialist|officer|counsel)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(legal|law|paralegal|policy|public\s+policy|legislative|regulatory|compliance|public\s+affairs|government\s+relations|patent|intellectual\s+property|gdpr)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 5. UI/UX Design, Creative & Media
class DesignMediaAdapter(BaseSectorAdapter):
    domain_id = "design_media"
    domain_name = "UI/UX Design, Creative & Media"

    ROLE_NOUNS = re.compile(
        r"\b(designer|animator|writer|artist|producer|intern|associate|specialist|fellow)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(ui/ux|product\s+design|ux\s+research|visual\s+design|graphic\s+design|motion\s+design|interaction\s+design|brand\s+designer|content\s+writer|copywriter|video\s+producer|3d\s+artist)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 6. Management Consulting, Strategy & Corporate Ops
class ConsultingStrategyAdapter(BaseSectorAdapter):
    domain_id = "consulting"
    domain_name = "Management Consulting & Strategy"

    ROLE_NOUNS = re.compile(
        r"\b(consultant|analyst|associate|fellow|intern|trainee|advisor)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(consulting|management\s+consulting|strategy|corporate\s+strategy|business\s+analyst|advisory|corporate\s+development|restructuring|transformation)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 7. Supply Chain, Logistics & Operations
class OperationsAdapter(BaseSectorAdapter):
    domain_id = "operations"
    domain_name = "Supply Chain, Logistics & Operations"

    ROLE_NOUNS = re.compile(
        r"\b(analyst|coordinator|specialist|engineer|associate|intern|trainee|planner)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|operations|manufacturing\s+engineering|plant\s+operations|quality\s+assurance|qa/qc)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# 8. Business, Marketing & Sales
class BusinessSalesAdapter(BaseSectorAdapter):
    domain_id = "business"
    domain_name = "Business, Growth, Product & Sales"

    ROLE_NOUNS = re.compile(
        r"\b(analyst|associate|specialist|coordinator|intern|fellow|consultant|bdr|sdr)\b",
        re.IGNORECASE,
    )
    KEYWORDS = re.compile(
        r"\b(growth|business\s+ops|operations|product\s+marketing|growth\s+marketing|account\s+executive|sales\s+engineering|strategy|business\s+development|revops|product\s+manager)\b",
        re.IGNORECASE,
    )

    def is_eligible(self, title: str, description: str = "") -> Tuple[bool, str]:
        if SENIOR_EXCLUDES.search(title):
            return False, ""
        if not (self.ROLE_NOUNS.search(title) or self.KEYWORDS.search(title)):
            return False, ""

        rtype = "internship" if INTERN_KEYWORDS.search(title) else "new_grad"
        return True, rtype


# SECTOR ADAPTER REGISTRY
SECTOR_ADAPTERS: Dict[str, BaseSectorAdapter] = {
    "tech": TechAdapter(),
    "finance": FinanceQuantAdapter(),
    "life_sciences": LifeSciencesAdapter(),
    "law_policy": LawPolicyAdapter(),
    "design_media": DesignMediaAdapter(),
    "consulting": ConsultingStrategyAdapter(),
    "operations": OperationsAdapter(),
    "business": BusinessSalesAdapter(),
}

def get_sector_adapter(domain: str) -> BaseSectorAdapter:
    return SECTOR_ADAPTERS.get(domain.lower(), SECTOR_ADAPTERS["tech"])

def is_role_eligible_for_domain(title: str, description: str = "", domain: str = "tech") -> Tuple[bool, str]:
    adapter = get_sector_adapter(domain)
    return adapter.is_eligible(title, description)

def get_all_supported_domains() -> List[Dict[str, str]]:
    return [{"id": k, "name": v.domain_name} for k, v in SECTOR_ADAPTERS.items()]
