import json
import os

# Part 1: Triggers & Configuration
part1_nodes = [
    {
        "parameters": {
            "httpMethod": "POST",
            "path": "manual-job-initiation",
            "responseMode": "onReceived",
            "options": {},
        },
        "id": "trigger-manual-paste",
        "name": "Track 1: Manual URL Paste",
        "type": "n8n-nodes-base.webhook",
        "typeVersion": 1,
        "position": [100, 300],
    },
    {
        "parameters": {"values": {"boolean": [{"name": "draft_mode", "value": True}]}},
        "id": "config-manual-mode",
        "name": "Configuration",
        "type": "n8n-nodes-base.set",
        "typeVersion": 1,
        "position": [250, 300],
    },
    # Seed Loader
    {
        "parameters": {"command": "python3 /home/user/hr_os/company_scanner.py"},
        "id": "seed-loader",
        "name": "Load Search Targets",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [100, 500],
    },
    {
        "parameters": {"rule": {"interval": [{"field": "hours", "interval": 12}]}},
        "id": "trigger-schedule",
        "name": "Schedule (12h)",
        "type": "n8n-nodes-base.cron",
        "typeVersion": 1,
        "position": [-100, 500],
    },
    # Splitter
    {
        "parameters": {
            "jsCode": """
            const targets = JSON.parse($input.first().json.stdout);
            return [
                { json: { platforms: targets.platforms } },
                { json: { companies: targets.companies } }
            ];
            """
        },
        "id": "target-splitter",
        "name": "Split Targets",
        "type": "n8n-nodes-base.code",
        "typeVersion": 1,
        "position": [300, 500],
    },
    # Iterator 1: Platforms
    {
        "parameters": {"fieldToSplitOut": "platforms"},
        "id": "iterator-platforms",
        "name": "Iterate Platforms",
        "type": "n8n-nodes-base.itemLists",
        "typeVersion": 1,
        "position": [500, 400],
    },
    # Iterator 2: Companies
    {
        "parameters": {"fieldToSplitOut": "companies"},
        "id": "iterator-companies",
        "name": "Iterate Companies",
        "type": "n8n-nodes-base.itemLists",
        "typeVersion": 1,
        "position": [500, 600],
    },
    # Discovery Engine
    {
        "parameters": {"command": "python3 /home/user/hr_os/career_crawler.py"},
        "id": "career-crawler",
        "name": "Autonomous Discovery",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [700, 600],
    },
    {
        "parameters": {"fieldToSplitOut": "discovered_jobs"},
        "id": "iterator-jobs",
        "name": "Iterate Discovered Jobs",
        "type": "n8n-nodes-base.itemLists",
        "typeVersion": 1,
        "position": [900, 600],
    },
    # Common JD Fetcher
    {
        "parameters": {
            "jsCode": "// --- Advanced Stealth Scraper Logic ---\nreturn {status: 'scraped', html: '...jd content...', url: $input.first().json.url || $input.first().json.job_url};"
        },
        "id": "node-fetch-jd",
        "name": "Stealth JD Fetcher",
        "type": "n8n-nodes-base.code",
        "typeVersion": 1,
        "position": [1100, 450],
    },
    # JD Analyzer (Extraction)
    {
        "parameters": {
            "modelId": "gemini-2.0-flash",
            "prompt": {
                "messages": [
                    {
                        "role": "user",
                        "content": "Extract the following from this Job Description HTML:\n1. Company Name\n2. Job Role\n3. Primary Location (City, Country)\n4. Country (ISO name)\n\nHTML: {{$json.html}}",
                    }
                ]
            },
        },
        "id": "node-jd-analyzer",
        "name": "JD Analyzer (Gemini)",
        "type": "n8n-nodes-base.googleGemini",
        "typeVersion": 1,
        "position": [1300, 450],
        "credentials": {"googleGeminiApi": {"id": "google-gemini-creds-id"}},
    },
    {
        "parameters": {
            "jsCode": """
            const analysis = $node[\"JD Analyzer (Gemini)\"].json;
            const input = $node[\"Stealth JD Fetcher\"].json;
            return {
                url: input.url,
                company_name: analysis.company_name || 'Unknown',
                job_role: analysis.job_role || 'Software Engineer',
                target_country: analysis.country || 'India',
                html: input.html
            };
            """
        },
        "id": "node-normalize-input",
        "name": "Normalize Input",
        "type": "n8n-nodes-base.code",
        "typeVersion": 1,
        "position": [1500, 450],
    },
    {
        "parameters": {
            "jsCode": """
            const html = $json.html.toLowerCase();
            const url = $json.url.toLowerCase();
            const role_keywords = ['intern', 'internship', 'co-op', 'trainee', 'student', 'summer analyst'];
            const has_role = role_keywords.some(k => url.includes(k) || html.includes(k));

            if (!has_role) return { pass: false, reason: "Not an internship role" };

            const auth_barriers = ['citizen only', 'security clearance', 'no visa sponsorship'];
            if (auth_barriers.some(k => html.includes(k))) return { pass: false, reason: "Authorization barrier" };

            const bad_timelines = ['class of 2024', 'class of 2025', 'graduating in 2024', 'graduating in 2025'];
            if (bad_timelines.some(k => html.includes(k))) return { pass: false, reason: "Batch/Timeline mismatch" };

            return { pass: true, reason: "Eligible" };
            """
        },
        "id": "regex-gate",
        "name": "Explicit Regex Gate",
        "type": "n8n-nodes-base.code",
        "typeVersion": 1,
        "position": [1700, 450],
    },
    {
        "parameters": {
            "conditions": {
                "boolean": [
                    {
                        "value1": '={{$node["Explicit Regex Gate"].json.pass}}',
                        "value2": True,
                    }
                ]
            }
        },
        "id": "gatekeeper-eligibility",
        "name": "Eligibility Gatekeeper",
        "type": "n8n-nodes-base.if",
        "typeVersion": 1,
        "position": [1900, 450],
    },
    {
        "parameters": {
            "operation": "executeQuery",
            "query": "SELECT * FROM company_intelligence WHERE name = $1 AND last_researched_at > NOW() - INTERVAL '90 days'",
            "additionalFields": {
                "queryParams": '={{$node["Normalize Input"].json.company_name}}'
            },
        },
        "id": "check-intel-cache",
        "name": "Check Intelligence Cache",
        "type": "n8n-nodes-base.postgres",
        "typeVersion": 1,
        "position": [2100, 450],
        "credentials": {"postgres": {"id": "postgres-creds-id"}},
    },
]

# Part 2: Research & Classification
part2_nodes = [
    {
        "parameters": {
            "conditions": {
                "boolean": [
                    {
                        "value1": '={{$node["Check Intelligence Cache"].json.length > 0}}',
                        "value2": True,
                    }
                ]
            }
        },
        "id": "switch-intel-exists",
        "name": "Intel in Cache?",
        "type": "n8n-nodes-base.if",
        "typeVersion": 1,
        "position": [2300, 450],
    },
    {
        "parameters": {
            "modelId": "gemini-1.5-pro",
            "prompt": {
                "messages": [
                    {
                        "role": "user",
                        "content": 'Deep research company: {{$node["Normalize Input"].json.company_name}}',
                    }
                ]
            },
        },
        "id": "node-research-company",
        "name": "Deep Research Node (Gemini)",
        "type": "n8n-nodes-base.googleGemini",
        "typeVersion": 1,
        "position": [2500, 300],
        "credentials": {"googleGeminiApi": {"id": "google-gemini-creds-id"}},
    },
    {
        "parameters": {
            "operation": "executeQuery",
            "query": "INSERT INTO company_intelligence (name, tech_stack_json) VALUES ($1, $2) ON CONFLICT (name) DO UPDATE SET tech_stack_json = $2, last_researched_at = NOW()",
            "additionalFields": {
                "queryParams": '={{$node["Normalize Input"].json.company_name}},{{JSON.stringify($json)}}'
            },
        },
        "id": "db-upsert-intel",
        "name": "Update Company Intel",
        "type": "n8n-nodes-base.postgres",
        "typeVersion": 1,
        "position": [2700, 300],
        "credentials": {"postgres": {"id": "postgres-creds-id"}},
    },
    {
        "parameters": {"jsCode": "return {track: 'software_ai'};"},
        "id": "node-track-classifier",
        "name": "Track Classifier",
        "type": "n8n-nodes-base.code",
        "typeVersion": 1,
        "position": [2900, 450],
    },
]

# Part 3: Skill Optimization
part3_nodes = [
    {
        "parameters": {"command": "python3 /home/user/hr_os/skill_optimizer.py"},
        "id": "node-skill-optimizer",
        "name": "Non-LLM Skill Optimizer",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [3100, 450],
    },
    {
        "parameters": {"command": "python3 /home/user/hr_os/resume_compiler.py"},
        "id": "node-latex-compiler",
        "name": "Local LaTeX Compiler",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [3300, 450],
    },
]

# Part 4: Draft Mode Router & Execution
part4_nodes = [
    {
        "parameters": {
            "conditions": {
                "boolean": [
                    {
                        "value1": '={{$node["Configuration"].json.draft_mode}}',
                        "value2": True,
                    }
                ]
            }
        },
        "id": "router-draft-mode",
        "name": "Is Draft Mode?",
        "type": "n8n-nodes-base.if",
        "typeVersion": 1,
        "position": [3500, 450],
    },
    {
        "parameters": {"command": "python3 /home/user/hr_os/git_archiver.py"},
        "id": "node-git-archiver",
        "name": "Git Archiver",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [3700, 300],
    },
    {
        "parameters": {"command": "python3 /home/user/hr_os/stealth_applicant.py"},
        "id": "node-stealth-form-filler",
        "name": "Stealth Form-Filler",
        "type": "n8n-nodes-base.executeCommand",
        "typeVersion": 1,
        "position": [3700, 600],
    },
]

# Part 5: Tracking
part5_nodes = [
    {
        "parameters": {
            "operation": "executeQuery",
            "query": "INSERT INTO applications (job_url, status) VALUES ($1, 'applied')",
            "additionalFields": {
                "queryParams": '={{$node["Normalize Input"].json.url}}'
            },
        },
        "id": "node-create-app-record",
        "name": "Create App Record",
        "type": "n8n-nodes-base.postgres",
        "typeVersion": 1,
        "position": [4000, 600],
        "credentials": {"postgres": {"id": "postgres-creds-id"}},
    }
]

connections = {
    "Track 1: Manual URL Paste": {
        "main": [[{"node": "Configuration", "type": "main", "index": 0}]]
    },
    "Configuration": {
        "main": [[{"node": "Stealth JD Fetcher", "type": "main", "index": 0}]]
    },
    "Schedule (12h)": {
        "main": [[{"node": "Load Search Targets", "type": "main", "index": 0}]]
    },
    "Load Search Targets": {
        "main": [[{"node": "Split Targets", "type": "main", "index": 0}]]
    },
    "Split Targets": {
        "main": [
            [{"node": "Iterate Platforms", "type": "main", "index": 0}],
            [{"node": "Iterate Companies", "type": "main", "index": 0}],
        ]
    },
    "Iterate Platforms": {
        "main": [[{"node": "Stealth JD Fetcher", "type": "main", "index": 0}]]
    },
    "Iterate Companies": {
        "main": [[{"node": "Autonomous Discovery", "type": "main", "index": 0}]]
    },
    "Autonomous Discovery": {
        "main": [[{"node": "Iterate Discovered Jobs", "type": "main", "index": 0}]]
    },
    "Iterate Discovered Jobs": {
        "main": [[{"node": "Stealth JD Fetcher", "type": "main", "index": 0}]]
    },
    "Stealth JD Fetcher": {
        "main": [[{"node": "JD Analyzer (Gemini)", "type": "main", "index": 0}]]
    },
    "JD Analyzer (Gemini)": {
        "main": [[{"node": "Normalize Input", "type": "main", "index": 0}]]
    },
    "Normalize Input": {
        "main": [[{"node": "Explicit Regex Gate", "type": "main", "index": 0}]]
    },
    "Explicit Regex Gate": {
        "main": [[{"node": "Eligibility Gatekeeper", "type": "main", "index": 0}]]
    },
    "Eligibility Gatekeeper": {
        "main": [[{"node": "Check Intelligence Cache", "type": "main", "index": 0}]]
    },
    "Check Intelligence Cache": {
        "main": [[{"node": "Intel in Cache?", "type": "main", "index": 0}]]
    },
    "Intel in Cache?": {
        "main": [
            [{"node": "node-track-classifier", "type": "main", "index": 0}],
            [{"node": "Deep Research Node (Gemini)", "type": "main", "index": 0}],
        ]
    },
    "Deep Research Node (Gemini)": {
        "main": [[{"node": "Update Company Intel", "type": "main", "index": 0}]]
    },
    "Update Company Intel": {
        "main": [[{"node": "node-track-classifier", "type": "main", "index": 0}]]
    },
    "node-track-classifier": {
        "main": [[{"node": "Non-LLM Skill Optimizer", "type": "main", "index": 0}]]
    },
    "Non-LLM Skill Optimizer": {
        "main": [[{"node": "Local LaTeX Compiler", "type": "main", "index": 0}]]
    },
    "Local LaTeX Compiler": {
        "main": [[{"node": "Is Draft Mode?", "type": "main", "index": 0}]]
    },
    "Is Draft Mode?": {
        "main": [
            [{"node": "Git Archiver", "type": "main", "index": 0}],
            [{"node": "Stealth Form-Filler", "type": "main", "index": 0}],
        ]
    },
    "Stealth Form-Filler": {
        "main": [[{"node": "Create App Record", "type": "main", "index": 0}]]
    },
}

all_nodes = part1_nodes + part2_nodes + part3_nodes + part4_nodes + part5_nodes

workflow = {
    "name": "buddywhitman_HR_OS_Master",
    "nodes": all_nodes,
    "connections": connections,
    "active": False,
    "settings": {},
    "meta": None,
}

with open("hr_os_deployment/hr_os_workflow.json", "w") as f:
    json.dump(workflow, f, indent=2)

print("Workflow generated successfully.")
