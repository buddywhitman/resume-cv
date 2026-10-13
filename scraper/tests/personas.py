"""Profiles used by the persona audits and the persona tests (profile dicts as the engine reads them)."""

_ENG = ["engineering/core_eng/mechanical", "engineering/hardware/robotics", "engineering/hardware/hwtest",
        "engineering/core_eng/energy", "engineering/core_eng/chemical", "engineering/core_eng/aerospace",
        "engineering/core_eng/marine_eng"]

PERSONAS = {
    # The real user whose feed motivated this work: working, 0-1 YOE, mechanical graduate in India.
    "mech graduate 0-1 YOE, Bengaluru/Hyderabad": {"profile": {
        "categories": _ENG, "cities": ["bengaluru", "hyderabad"], "location_countries": ["in"],
        "work_auth": {"in": ["authorised", "citizen"]}, "employment_types": ["full_time"],
        "education": "bachelors", "education_status": "completed", "stage": "professional",
        "exp": [0, 1], "skills": ["ansys", "autocad", "cad", "excel", "solidworks"],
        "requires_sponsorship": False, "open_to_relocation": False}},
    "student CS UG, India": {"profile": {
        "categories": ["engineering/software", "data_ai/data"], "cities": ["bengaluru"],
        "location_countries": ["in"], "work_auth": {"in": ["citizen"]},
        "employment_types": ["internship", "new_grad_program", "full_time"], "education": "bachelors",
        "education_status": "pursuing", "stage": "in_college", "exp": [0, 1], "grad_year": 2027,
        "field_of_study": "cs", "skills": ["python", "sql"]}},
    "student nursing UG, US": {"profile": {
        "categories": ["healthcare/nursing"], "location_countries": ["us"], "work_auth": {"us": ["citizen"]},
        "employment_types": ["internship", "part_time"], "education": "bachelors",
        "education_status": "pursuing", "stage": "in_college", "exp": [0, 1], "grad_year": 2027,
        "field_of_study": "nursing"}},
    "new grad commerce, UK": {"profile": {
        "categories": ["finance", "business"], "location_countries": ["uk"], "work_auth": {"uk": ["citizen"]},
        "employment_types": ["full_time", "new_grad_program"], "education": "bachelors",
        "education_status": "completed", "stage": "professional", "exp": [0, 1], "field_of_study": "commerce"}},
    "1-3 YOE software, Germany": {"profile": {
        "categories": ["engineering/software"], "location_countries": ["de"], "work_auth": {"de": ["citizen"]},
        "employment_types": ["full_time"], "education": "bachelors", "stage": "professional",
        "exp": [1, 3], "field_of_study": "cs", "skills": ["java", "spring"]}},
    "5-8 YOE senior software, US": {"profile": {
        "categories": ["engineering/software"], "location_countries": ["us"], "work_auth": {"us": ["citizen"]},
        "employment_types": ["full_time"], "education": "masters", "stage": "professional",
        "exp": [5, 8], "field_of_study": "cs", "skills": ["python", "aws"]}},
    "10+ YOE manager, India": {"profile": {
        "categories": ["engineering/software", "business"], "location_countries": ["in"],
        "work_auth": {"in": ["citizen"]}, "employment_types": ["full_time"], "education": "bachelors",
        "stage": "professional", "exp": [10, 20], "field_of_study": "cs"}},
}
