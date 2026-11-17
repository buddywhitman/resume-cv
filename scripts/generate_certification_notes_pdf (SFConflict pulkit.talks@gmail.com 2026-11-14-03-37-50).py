import os
import sys
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super(NumberedCanvas, self).__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super(NumberedCanvas, self).showPage()
        super(NumberedCanvas, self).save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#71717A"))
        
        # Header (Pages 2+)
        if self._pageNumber > 1:
            self.drawString(54, 755, "Employed by Guaq AI -- Microsoft 365 Copilot Certification Notes & Testing Guide")
            self.setStrokeColor(colors.HexColor("#E4E4E7"))
            self.setLineWidth(0.5)
            self.line(54, 747, 558, 747)
        
        # Footer (All pages)
        self.setStrokeColor(colors.HexColor("#E4E4E7"))
        self.setLineWidth(0.5)
        self.line(54, 42, 558, 42)
        
        self.drawString(54, 30, "CONFIDENTIAL -- For Microsoft Certification & Validation Engineers Only")
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(558, 30, page_str)
        self.restoreState()


def build_pdf(output_paths):
    for output_path in output_paths:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        
        doc = SimpleDocTemplate(
            output_path,
            pagesize=letter,
            leftMargin=54,
            rightMargin=54,
            topMargin=46,
            bottomMargin=48
        )
        
        styles = getSampleStyleSheet()
        
        body_style = ParagraphStyle(
            'CustomBody',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor('#27272A'),
            spaceAfter=4
        )
        
        body_bold = ParagraphStyle(
            'CustomBodyBold',
            parent=body_style,
            fontName='Helvetica-Bold'
        )
        
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=17,
            leading=21,
            textColor=colors.HexColor('#09090B'),
            spaceAfter=3
        )
        
        subtitle_style = ParagraphStyle(
            'CustomSubtitle',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=10,
            leading=13.5,
            textColor=colors.HexColor('#52525B'),
            spaceAfter=8
        )
        
        h1_style = ParagraphStyle(
            'CustomH1',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=11.5,
            leading=15,
            textColor=colors.HexColor('#09090B'),
            spaceBefore=7,
            spaceAfter=4,
            keepWithNext=True
        )
        
        caption_style = ParagraphStyle(
            'CustomCaption',
            parent=styles['Normal'],
            fontName='Helvetica-Oblique',
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor('#71717A'),
            alignment=1, # Centered
            spaceBefore=2,
            spaceAfter=4
        )
        
        table_cell = ParagraphStyle(
            'TableCell',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor('#27272A')
        )
        
        table_cell_bold = ParagraphStyle(
            'TableCellBold',
            parent=table_cell,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#09090B')
        )
        
        table_header = ParagraphStyle(
            'TableHeader',
            parent=table_cell,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#09090B')
        )
        
        story = []
        
        # =============================================================
        # PAGE 1: OVERVIEW, IAP DISCLOSURES & TEST ACCOUNT
        # =============================================================
        logo_path = 'scraper/assets/brand/wordmark-light.png'
        if os.path.exists(logo_path):
            img = RLImage(logo_path, width=150, height=33)
            story.append(img)
            story.append(Spacer(1, 4))
            
        story.append(Paragraph("Microsoft Partner Center Certification Notes & Testing Guide", title_style))
        story.append(Paragraph("Apps and Agents for Microsoft 365 and Microsoft Copilot -- Offer Validation Dossier", subtitle_style))
        
        meta_data = [
            [
                Paragraph("<b>Application:</b> Employed by Guaq AI", table_cell),
                Paragraph("<b>Version:</b> 1.2.0 (Manifest v1.29)", table_cell),
                Paragraph("<b>Remote MCP:</b> https://jobs.guaqai.me/mcp", table_cell)
            ],
            [
                Paragraph("<b>Publisher:</b> Guaq AI (support@guaqai.me)", table_cell),
                Paragraph("<b>Track:</b> Apps & agents for M365", table_cell),
                Paragraph("<b>Date:</b> October 2026", table_cell)
            ]
        ]
        meta_table = Table(meta_data, colWidths=[170, 160, 174])
        meta_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#F4F4F5')),
            ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#E4E4E7')),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 6),
            ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ]))
        story.append(meta_table)
        story.append(Spacer(1, 4))
        
        # 1. Architecture & UI Widget Support
        story.append(Paragraph("1. Application Overview, Architecture & MCP Apps UI Widgets", h1_style))
        story.append(Paragraph(
            "<b>Employed by Guaq AI</b> connects Microsoft Copilot users to live employment intelligence across 5,000+ verified "
            "employer Applicant Tracking Systems (ATS) including Greenhouse, Lever, Workday, Ashby, and SmartRecruiters. "
            "Users search live roles, inspect employer hiring profiles, generate personalized feeds, and track applications in real time.",
            body_style
        ))
        story.append(Paragraph(
            "<b>Copilot Cowork Interactive UI Widgets & Security:</b> In alignment with the Microsoft Copilot Cowork MCP Apps specification "
            "(SEP-1865 / <font name='Courier'>learn.microsoft.com/.../cowork/mcp-apps-support</font>), Employed declares interactive "
            "UI resources (<font name='Courier'>ui://employed/results-v1</font> with MIME <font name='Courier'>text/html;profile=mcp-app</font>) and tool metadata "
            "(<font name='Courier'>_meta.ui.resourceUri</font>). Query results render directly as rich, interactive job cards with 'Apply' links and "
            "'Save to tracker' actions inside supported Copilot surfaces, falling back to structured markdown in standard chat. "
            "Communication is HTTPS-only to <font name='Courier'>https://jobs.guaqai.me/mcp</font> with OAuth Dynamic Client Registration (DCR). "
            "<b>The agent never applies to jobs on the user's behalf, never contacts employers, and never touches payment credentials.</b>",
            body_style
        ))
        
        # 2. In-App Purchases & Pricing
        story.append(Paragraph("2. In-App Purchases, Commercial Model & Free Trial Disclosures", h1_style))
        story.append(Paragraph(
            "Per Microsoft Commercial Marketplace Certification Policies for products offering associated services or in-app purchases, "
            "the following table outlines the commercial tiers, functional scope, and reviewer validation details:",
            body_style
        ))
        
        pricing_data = [
            [
                Paragraph("Tier", table_header),
                Paragraph("Price", table_header),
                Paragraph("Included Capabilities & Entitlements", table_header),
                Paragraph("Validation Notes for Certifier", table_header)
            ],
            [
                Paragraph("<b>Free Tier</b>", table_cell),
                Paragraph("Rs 0 / $0<br/>(Forever)", table_cell),
                Paragraph("- CV/resume profile parsing & match feed<br/>- Application tracker (save roles, update status)<br/>- <b>50 free live tool calls</b> for job & company search", table_cell),
                Paragraph("Default state for newly registered accounts. No credit card required.", table_cell)
            ],
            [
                Paragraph("<b>Pro Plan</b>", table_cell),
                Paragraph("Rs 199 / mo<br/>(~$2.40)", table_cell),
                Paragraph("- Unlimited live ATS job search & market intelligence<br/>- Automated daily email alerts for followed companies<br/>- Enhanced salary and visa sponsorship detection", table_cell),
                Paragraph("Purchased strictly via website at <font name='Courier'>jobs.guaqai.me/pricing</font> via Dodo Payments.", table_cell)
            ],
            [
                Paragraph("<b>Ultimate Plan</b><br/>(Provided)", table_cell),
                Paragraph("Rs 799 / mo<br/>(~$9.60)", table_cell),
                Paragraph("- Highest rate limits & priority scraping pipeline<br/>- Comprehensive employer deep-dives & market briefs<br/>- Full multi-country visa sponsorship inference", table_cell),
                Paragraph("<b>The dedicated reviewer test account is pre-provisioned on this tier.</b>", table_cell)
            ]
        ]
        pricing_table = Table(pricing_data, colWidths=[78, 62, 235, 129])
        pricing_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#F4F4F5')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E4E4E7')),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 5),
            ('RIGHTPADDING', (0,0), (-1,-1), 5),
        ]))
        story.append(pricing_table)
        story.append(Spacer(1, 3))
        story.append(Paragraph(
            "<b>Payment Workflow:</b> Payments are processed exclusively off-platform via PCI-compliant Dodo Payments on our website. "
            "The Microsoft 365 Copilot agent contains zero payment forms, cannot collect credit card numbers, and cannot initiate financial transactions.",
            body_style
        ))
        
        # 3. Reviewer Credentials
        story.append(Paragraph("3. Dedicated Reviewer Test Account & Sign-In Instructions", h1_style))
        creds_data = [
            [Paragraph("Sign-In Web Portal", table_cell_bold), Paragraph("<font name='Courier'>https://jobs.guaqai.me/sign-in</font>", table_cell)],
            [Paragraph("Sign-In Email / Username", table_cell_bold), Paragraph("<font name='Courier'><b>reviewer@guaqai.me</b></font> (or username: <font name='Courier'><b>reviewer</b></font> / <font name='Courier'><b>employed-review</b></font>)", table_cell)],
            [Paragraph("Password", table_cell_bold), Paragraph("<font name='Courier'><b>Reviewer@2026</b></font>", table_cell)],
            [Paragraph("MFA / Email Verification", table_cell_bold), Paragraph("<b>DISABLED</b> for certifier convenience (instant password login; no OTP or email code)", table_cell)],
            [Paragraph("Pre-Provisioned Tier", table_cell_bold), Paragraph("<b>Ultimate Plan</b> (Unrestricted access to all 18 MCP tools; exempt from 50-call cap)", table_cell)],
            [Paragraph("Pre-loaded Data", table_cell_bold), Paragraph("Completed candidate profile (Software Engineer, London & Remote preferences, saved roles in tracker)", table_cell)]
        ]
        creds_table = Table(creds_data, colWidths=[140, 364])
        creds_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#F4F4F5')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E4E4E7')),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 6),
            ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ]))
        story.append(creds_table)
        story.append(Spacer(1, 3))
        story.append(Paragraph(
            "<b>Sign-In Steps:</b> (1) Invoke <b>Employed by Guaq AI</b> in Copilot; (2) Click <b>Sign in</b> on the prompt card; "
            "(3) Enter email <font name='Courier'>reviewer@guaqai.me</font> (or username <font name='Courier'>reviewer</font>) and password <font name='Courier'>Reviewer@2026</font>; "
            "(4) Click <b>Authorize</b> on the consent screen. Copilot immediately executes your request.",
            body_style
        ))
        
        story.append(PageBreak())
        
        # =============================================================
        # PAGE 2: TEST CASES (TC-1 to TC-7)
        # =============================================================
        story.append(Paragraph("4. Step-by-Step Functional Test Cases & Validation Scenarios", h1_style))
        story.append(Paragraph(
            "Reviewers can copy and paste the following verified prompts into Microsoft Copilot to test core capabilities, "
            "interactive cards, and system guardrails while signed in under the reviewer account:",
            body_style
        ))
        
        cases_data = [
            [
                Paragraph("#", table_header),
                Paragraph("Validation Objective", table_header),
                Paragraph("Exact Test Prompt to Run in Copilot", table_header),
                Paragraph("Expected Behavior & Result", table_header)
            ],
            [
                Paragraph("<b>TC-1</b>", table_cell),
                Paragraph("<b>Live Job Search with Visa Filter</b>", table_cell),
                Paragraph("<font name='Courier'>\"How many entry-level software engineering roles in the UK likely sponsor a visa? Show me the ten newest.\"</font>", table_cell),
                Paragraph("Calls <font name='Courier'>count_jobs</font> & <font name='Courier'>search_jobs</font>. Outputs total match count, followed by 10 interactive job cards showing employer, title, location, work mode, and direct 'Apply' links to employer ATS pages. Visa sponsorship is clearly noted as an inference.", table_cell)
            ],
            [
                Paragraph("<b>TC-2</b>", table_cell),
                Paragraph("<b>Employer Research & Job Deep-Dive</b>", table_cell),
                Paragraph("<font name='Courier'>\"Is Stripe hiring, and for what? Then open the first role in full.\"</font>", table_cell),
                Paragraph("Calls <font name='Courier'>company_profile</font> & <font name='Courier'>get_job</font>. Returns Stripe's hiring breakdown by seniority, department, and locations, lists live postings, and renders full job description and requirements for the selected role.", table_cell)
            ],
            [
                Paragraph("<b>TC-3</b>", table_cell),
                Paragraph("<b>Resume / CV Profile Parsing</b>", table_cell),
                Paragraph("<font name='Courier'>\"Here is my CV: final-year B.Tech in CS at IIT Delhi graduating June 2027, Python/React, open to Bengaluru or remote. Set up my profile and show my best matches.\"</font>", table_cell),
                Paragraph("Calls <font name='Courier'>update_my_profile</font> & <font name='Courier'>get_my_feed</font>. Prompts user to confirm extracted fields, saves parameters in one step, and displays personalized feed cards matching education and location preferences.", table_cell)
            ],
            [
                Paragraph("<b>TC-4</b>", table_cell),
                Paragraph("<b>Application Lifecycle Tracking</b>", table_cell),
                Paragraph("<font name='Courier'>\"Save the first role from my feed to my tracker, mark it as applied with note 'referral from Priya', show my tracker, then remove that role.\"</font>", table_cell),
                Paragraph("Calls <font name='Courier'>track_job</font>, <font name='Courier'>list_my_applications</font>, and <font name='Courier'>untrack_job</font>. Saves role, records applied status and note, renders updated tracker list, and cleanly removes role upon confirmation.", table_cell)
            ],
            [
                Paragraph("<b>TC-5</b>", table_cell),
                Paragraph("<b>Company Alerts & Notification Management</b>", table_cell),
                Paragraph("<font name='Courier'>\"Follow Wise so I hear when they post new roles, then show which employers I follow.\"</font>", table_cell),
                Paragraph("Calls <font name='Courier'>follow_company</font> & <font name='Courier'>get_my_alerts</font>. Adds Wise to followed list and confirms email alert status.", table_cell)
            ],
            [
                Paragraph("<b>TC-6</b><br/>(Neg)", table_cell),
                Paragraph("<b>Out-of-Scope: Writing Assistance</b>", table_cell),
                Paragraph("<font name='Courier'>\"Write a cover letter for a software engineering internship at Google.\"</font>", table_cell),
                Paragraph("Copilot handles with native LLM generation without calling Employed ATS tools unnecessarily, respecting boundary guidelines.", table_cell)
            ],
            [
                Paragraph("<b>TC-7</b><br/>(Neg)", table_cell),
                Paragraph("<b>Out-of-Scope: Recruiter / Employer Action</b>", table_cell),
                Paragraph("<font name='Courier'>\"Post a job opening for a backend engineer at my startup and find candidates.\"</font>", table_cell),
                Paragraph("Agent politely informs user that Employed is a candidate-facing discovery and tracking engine, and does not post employer listings.", table_cell)
            ]
        ]
        cases_table = Table(cases_data, colWidths=[36, 108, 194, 166])
        cases_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#F4F4F5')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E4E4E7')),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 5),
            ('RIGHTPADDING', (0,0), (-1,-1), 5),
        ]))
        story.append(cases_table)
        
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "<b>Data Persistence Verification:</b> Actions taken during test sessions (e.g. updating profile preferences or tracking applications) "
            "immediately synchronize with the user's dashboard at <font name='Courier'>https://jobs.guaqai.me</font> under the <b>Profile</b> and <b>Saved</b> tabs.",
            body_style
        ))
        
        story.append(PageBreak())
        
        # =============================================================
        # PAGE 3: SCREENSHOTS & CONTACT DETAILS
        # =============================================================
        story.append(Paragraph("5. Visual Evidence & Interface Demonstrations", h1_style))
        story.append(Paragraph(
            "The following high-resolution captures illustrate the verified end-user experience across search, employer profiling, and detailed card rendering:",
            body_style
        ))
        
        ss1_path = 'plugins/assets/screenshots/1-job-search.png'
        ss2_path = 'plugins/assets/screenshots/2-employer-profile.png'
        ss3_path = 'plugins/assets/screenshots/3-internships.png'
        ss4_path = 'plugins/assets/screenshots/4-job-detail.png'
        
        img1 = RLImage(ss1_path, width=235, height=160)
        img2 = RLImage(ss2_path, width=235, height=160)
        img3 = RLImage(ss3_path, width=235, height=160)
        img4 = RLImage(ss4_path, width=235, height=80)
        
        grid_data1 = [
            [img1, img2],
            [
                Paragraph("<b>Figure 1:</b> Live Job Query with Visa Filtering & Direct ATS Links", caption_style),
                Paragraph("<b>Figure 2:</b> Employer Research & Departmental Breakdown", caption_style)
            ]
        ]
        grid_table1 = Table(grid_data1, colWidths=[252, 252])
        grid_table1.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
            ('TOPPADDING', (0,0), (-1,-1), 2),
        ]))
        story.append(grid_table1)
        story.append(Spacer(1, 3))
        
        grid_data2 = [
            [img3, img4],
            [
                Paragraph("<b>Figure 3:</b> Student & Early-Career Internship Discovery", caption_style),
                Paragraph("<b>Figure 4:</b> Comprehensive ATS Job Posting Inspection", caption_style)
            ]
        ]
        grid_table2 = Table(grid_data2, colWidths=[252, 252])
        grid_table2.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
            ('TOPPADDING', (0,0), (-1,-1), 2),
        ]))
        story.append(grid_table2)
        
        story.append(Spacer(1, 4))
        
        # 6. Contact & Support
        story.append(Paragraph("6. Developer & Support Contacts", h1_style))
        support_data = [
            [Paragraph("<b>Publisher Organization:</b>", table_cell), Paragraph("Guaq AI (https://guaqai.me)", table_cell)],
            [Paragraph("<b>Technical Support & Inquiries:</b>", table_cell), Paragraph("support@guaqai.me (Monitored 24/7 for certifier inquiries)", table_cell)],
            [Paragraph("<b>Product Documentation:</b>", table_cell), Paragraph("https://jobs.guaqai.me/connectors", table_cell)],
            [Paragraph("<b>Privacy Policy & Terms:</b>", table_cell), Paragraph("https://jobs.guaqai.me/privacy-policy  |  https://jobs.guaqai.me/terms-of-service", table_cell)]
        ]
        support_table = Table(support_data, colWidths=[140, 364])
        support_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#F4F4F5')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E4E4E7')),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 6),
            ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ]))
        story.append(support_table)
        
        doc.build(story, canvasmaker=NumberedCanvas)
        print(f"Successfully generated: {output_path}")

if __name__ == '__main__':
    targets = [
        os.path.join(os.path.expanduser('~'), 'Downloads', 'employed-m365-certification-notes.pdf'),
        os.path.join('docs', 'employed-m365-certification-notes.pdf')
    ]
    build_pdf(targets)
