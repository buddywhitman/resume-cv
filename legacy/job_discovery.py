import json
import urllib.parse
import sys
import os

def generate_discovery_urls(config_path):
    """
    Reads search_config.json and outputs a list of target URLs for the Scraper.
    """
    if not os.path.exists(config_path):
        return []

    with open(config_path, 'r') as f:
        config = json.load(f)

    urls = []

    for strategy in config.get("search_strategies", []):
        if strategy["platform"] == "google_jobs":
            # Generate Google Dork URLs
            for role in strategy["roles"]:
                for loc in strategy["locations"]:
                    query = strategy["query_template"].format(role=role, location=loc)
                    # Add extra keywords
                    if "keywords" in strategy:
                        query += " " + " OR ".join(strategy["keywords"])
                    
                    encoded_query = urllib.parse.quote(query)
                    urls.append({
                        "url": f"https://www.google.com/search?q={encoded_query}&ibp=htl;jobs",
                        "source": "google_dork",
                        "meta": {"role": role, "location": loc}
                    })

        elif strategy["platform"] == "linkedin_guest":
            # Generate LinkedIn Guest Search URLs
            base = strategy["base_url"]
            params = strategy["params"].copy()
            # If we had dynamic roles, we'd iterate here too. 
            # For now, taking base params.
            query_string = urllib.parse.urlencode(params)
            urls.append({
                "url": f"{base}?{query_string}",
                "source": "linkedin_guest",
                "meta": params
            })

    return urls

if __name__ == "__main__":
    # Output JSON list of URLs to stdout for n8n to consume
    config_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "search_config.json")
    try:
        discovery_list = generate_discovery_urls(config_file)
        print(json.dumps(discovery_list))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
