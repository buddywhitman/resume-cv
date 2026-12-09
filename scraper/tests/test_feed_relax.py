"""The feed is never empty: relaxation order, work-mode labels, broadened role types."""
import unittest

import dashboard
import feed_relax as fr


class Relax(unittest.TestCase):
    def test_work_mode_labels_become_ids_and_junk_is_dropped(self):
        self.assertEqual(fr.normalize_work_modes(["In office", "Remote", "hybrid", "nonsense"]),
                         ["office", "remote"])
        self.assertEqual(fr.normalize_work_modes(None), [])

    def test_broad_role_types_add_trainee_and_entry_level_full_time(self):
        exact = dashboard.role_type_condition(["internship"])
        broad = dashboard.role_type_condition(["internship", "new_grad"], broad=True)
        self.assertNotIn("trainee", exact)
        self.assertIn("'trainee'", broad)
        self.assertIn("COALESCE(yoe_min, 0) <= 1", broad)
        self.assertIn("'full_time'", broad)


class GenerousChips(unittest.TestCase):
    """A chip may only remove what the posting contradicts, and chips in one group are OR-ed."""

    def test_internship_and_full_time_are_either_not_both(self):
        sql, params = dashboard.kind_condition(["internship"], ["full_time"])
        self.assertTrue(sql.startswith("(") and " OR " in sql, sql)
        self.assertEqual(params[0], ["internship"])
        self.assertEqual(sql.count("%s"), len(params))

    def test_full_time_keeps_permanent_contract_and_unstated(self):
        sql, params = dashboard.employment_condition(["full_time"])
        self.assertIn("<> ALL(%s)", sql)
        self.assertIn("<> 'internship'", sql)
        for kept in ("permanent", "contract", "fellowship", "full_time"):
            self.assertNotIn(kept, params[0])
        for gone in ("part_time", "volunteer", "freelance"):
            self.assertIn(gone, params[0])

    def test_part_time_stays_exact(self):
        sql, params = dashboard.employment_condition(["part_time"])
        self.assertIn("= ANY(%s)", sql)
        self.assertIn("part-time", params[0])
        self.assertEqual(dashboard.employment_condition([]), ("", []))

    def test_work_mode_is_remote_or_office(self):
        remote = dashboard.work_mode_condition(["Remote"])
        office = dashboard.work_mode_condition(["In office"])
        self.assertIn("= 'remote'", remote)
        self.assertTrue(office.startswith("NOT "), office)
        self.assertEqual(dashboard.work_mode_condition(["hybrid"]), office)
        self.assertEqual(dashboard.work_mode_condition(["remote", "on_site"]), "")


class LevelsAndTerms(unittest.TestCase):
    """Level chips pick stages; Hours & contract chips narrow the jobs; students stay entry level."""

    def test_new_grad_and_part_time_means_part_time_new_grad_roles(self):
        sql, params = dashboard.kind_condition(["new_grad"], ["part_time"])
        self.assertIn(" AND ", sql)
        self.assertNotIn(" OR LOWER(COALESCE(employment_type", sql)
        self.assertEqual(params[0], ["new_grad"])  # no internship arm was added
        self.assertNotIn(["internship"], params)
        self.assertEqual(sql.count("%s"), len(params))

    def test_internship_survives_hours_chips(self):
        sql, params = dashboard.kind_condition(["internship", "new_grad"], ["full_time"])
        self.assertTrue(sql.startswith("(") and " OR " in sql)
        self.assertEqual(params[0], ["internship"])
        self.assertEqual(sql.count("%s"), len(params))

    def test_permanent_is_about_duration_not_hours(self):
        sql, params = dashboard.employment_condition(["permanent"])
        self.assertIn("contract", params[0])
        self.assertNotIn("part_time", params[0])
        ft_sql, ft_params = dashboard.employment_condition(["full_time"])
        self.assertIn("part_time", ft_params[0])
        self.assertNotIn("contract", ft_params[0])

    def test_still_studying(self):
        S = dashboard.still_studying
        self.assertTrue(S({"stage": "in_college", "exp": [0, 3]}))
        self.assertTrue(S({"status": "Student"}))
        self.assertTrue(S({"stage": "professional", "education_status": "pursuing", "exp": [0, 1]}))
        self.assertFalse(S({"stage": "in_college", "exp": [3, 5]}))
        self.assertFalse(S({"stage": "professional", "exp": [0, 1]}))
        self.assertFalse(S({}))

    def test_the_student_gate_is_applied_and_survives_the_floor(self):
        src = __import__("inspect").getsource(dashboard.build_scored_jobs)
        self.assertIn("if still_studying(_p):", src)
        self.assertIn("ENTRY_LEVEL_SQL", src)
        for bad in ("'mid'", "'senior'"):
            self.assertNotIn(bad, dashboard.ENTRY_LEVEL_SQL)

    def test_grade_suffixes_set_the_level(self):
        import taxonomy
        from hierarchical_tagger import tag_job_hierarchical as tag
        self.assertEqual(taxonomy.title_rank_numeral("Software Engineer III, Ads"), "senior")
        self.assertEqual(taxonomy.title_rank_numeral("Electrical Engineer II/III"), "mid")
        for not_a_grade in ("Class II Driver", "Tier III Technician", "Engineer 5G",
                            "Developer - 2 positions", "Analyst, 3 months", "Analyst 2026",
                            "After Care Teacher (3:00 - 5:30 p.m.)",
                            "Machinist Technician- 4 Shift Options"):
            self.assertEqual(taxonomy.title_rank_numeral(not_a_grade), "", not_a_grade)
        r = tag("Software Engineer III", "0-1 years of experience", "")
        self.assertEqual((r["exp_level"], r["yoe_min"] >= 3), ("senior", True))
        self.assertEqual(tag("Associate III", "", "")["exp_level"], "senior")
        self.assertEqual(tag("Analyst II", "", "")["exp_level"], "mid")
        self.assertEqual(tag("New Grad Software Engineer I", "", "")["exp_level"], "new_grad")
        self.assertEqual(tag("Intern II", "", "")["exp_level"], "internship")


class FamiliesAndRanking(unittest.TestCase):
    def test_a_leaf_widens_to_its_family_and_keeps_itself(self):
        import taxonomy
        self.assertEqual(taxonomy.widen_leaves(["data_ai/ai_ml/nlp"]),
                         ["data_ai/ai_ml", "data_ai/ai_ml/nlp"])
        self.assertEqual(taxonomy.widen_leaves(["data_ai/ai_ml"]), ["data_ai/ai_ml"])
        self.assertEqual(taxonomy.widen_leaves(["engineering"]), ["engineering"])

    def test_the_exact_subfield_outranks_its_family(self):
        import taxonomy
        picks = ["data_ai/ai_ml", "data_ai/ai_ml/nlp"]
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/nlp", picks), 1.0)
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/cv", picks), 0.7)
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/cv", ["data_ai/ai_ml"]), 1.0)

    def test_only_work_authorisation_is_loosened_and_it_ranks_instead(self):
        calls = []

        def fake(cur, **kw):
            calls.append(kw)
            rows = dashboard.ScoredJobs()
            rows.match_total = 3 if len(calls) == 1 else 500
            return rows

        real = dashboard.build_scored_jobs
        dashboard.build_scored_jobs = fake
        try:
            out = dashboard.build_feed_relaxed(None, {"user_prefs_str": "{}"})
        finally:
            dashboard.build_scored_jobs = real
        self.assertEqual(out.match_total, 500)
        self.assertTrue(calls[1].get("routes_as_rank"))
        self.assertEqual(len(out.relaxed), 1)


class FakeCursor:
    """Records the SQL build_scored_jobs runs; returns an empty feed."""
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append((sql, list(params or [])))
        if params is not None:
            self.assertable = sql
        assert sql.count("%s") == len(params or []), (sql.count("%s"), len(params or []))

    def fetchone(self):
        return (0, 0)

    def fetchall(self):
        return []


class RankNotFilter(unittest.TestCase):
    """Preferences and chips order the feed; only stated requirements exclude."""

    PREFS = {"stage": "professional", "exp": [0, 2], "education": "bachelors",
             "categories": ["product/tpm"], "cities": ["bengaluru"],
             "work_auth": {"in": ["citizen"]}}

    def where(self, **kw):
        cur = FakeCursor()
        dashboard.build_scored_jobs(cur, "", "", __import__("json").dumps(self.PREFS), **kw)
        count_sql = cur.sql[0][0]
        return count_sql.split(" WHERE ", 1)[1], cur.sql[-1][0]

    def test_chips_never_reach_the_where_clause(self):
        plain, _ = self.where()
        chips, select = self.where(categories=["finance/ib"], cities=["pune"], org_types=["mnc"],
                                   work_modes=["remote"], employment_kinds=["part_time"],
                                   location_scopes=["us"], exclude_unpaid=True)
        self.assertEqual(plain, chips)
        for word in ("category_path", "org_type", "pay_kind", "%pune%"):
            self.assertNotIn(word, chips)
        self.assertIn("AS rank", select)
        self.assertIn("ORDER BY tier ASC, is_exact DESC, loose ASC, rank DESC", select)

    def test_stated_requirements_still_exclude(self):
        where, _ = self.where()
        self.assertIn("education_req", where)         # stated degree above theirs
        self.assertIn("yoe_min <= %s", where)          # stated years above theirs
        self.assertIn("location_scope", where)         # work authorisation routes

    def test_tpm_in_bengaluru_then_product_then_the_rest(self):
        D = dashboard
        sql, params = D.feed_rank_sql(self.PREFS, auth_scopes=["india"])
        self.assertEqual(sql.count("%s"), len(params))
        self.assertIn(["product/tpm"], params)
        leaf = D.RANK_FIELD + D.RANK_FIELD_STEP["leaf"]
        family = D.RANK_FIELD + D.RANK_FIELD_STEP["family"]
        adjacent = D.RANK_FIELD + D.RANK_FIELD_STEP["adjacent"]
        for pts in (leaf, family, adjacent, D.RANK_PLACE):
            self.assertIn(f"THEN {pts}", sql)
        # TPM in Bengaluru > PM in Bengaluru > a related field in Bengaluru > TPM elsewhere
        # in India > anything else in Bengaluru.
        home = D.RANK_FINE["home"]
        order = [leaf + D.RANK_PLACE, family + D.RANK_PLACE, adjacent + D.RANK_PLACE,
                 leaf + home, D.RANK_PLACE]
        self.assertEqual(order, sorted(order, reverse=True))

    def test_layers_outweigh_everything_below_them(self):
        D = dashboard
        below_field = D.RANK_LEVEL + 3 * D.RANK_CHIP + D.RANK_PLACE + sum(D.RANK_FINE.values())
        self.assertGreater(D.RANK_FIELD, D.RANK_LEVEL)
        self.assertGreater(D.RANK_PLACE, max(D.RANK_FIELD_STEP.values()))
        self.assertGreater(D.RANK_TRACKED, D.RANK_FIELD + max(D.RANK_FIELD_STEP.values()) + below_field)

    def test_lucky_leads_with_the_most_offbeat_roles_they_can_take(self):
        """Not the feed upside down (that is mostly postings missing fields): unrelated
        fields first, then adjacent, then their own, unknown last; shuffled per day."""
        cur = FakeCursor()
        dashboard.build_scored_jobs(cur, "", "", __import__("json").dumps(self.PREFS), sort_by="lucky")
        select = cur.sql[-1][0]
        self.assertIn("ORDER BY tier ASC, offbeat ASC, md5(id::text || %s)", select)
        sql, params = dashboard.feed_offbeat_sql(self.PREFS)
        self.assertEqual(sql.count("%s"), len(params))
        self.assertIn(["product"], params)                 # their own field: band 2
        self.assertIn("business", params[2])               # adjacent: band 1
        self.assertIn("THEN 3", sql)                       # no field stated: last

    def test_level_stated_outranks_level_guessed(self):
        D = dashboard
        self.assertGreater(D.RANK_LEVEL_WIDE, D.RANK_LEVEL_GUESS)
        sql, params = D.feed_rank_sql({"kinds": ["internship"]}, role_types=["internship"])
        self.assertEqual(sql.count("%s"), len(params))
        self.assertIn(f"THEN {D.RANK_LEVEL_GUESS}", sql)
        self.assertIn("NOT ('seniority' = ANY", sql)

    def test_missing_fields_score_nothing_rather_than_being_removed(self):
        sql, _ = dashboard.feed_rank_sql({"categories": ["product/tpm"]})
        self.assertIn("ELSE 0 END", sql)

    def test_paid_only_sinks_rather_than_hides(self):
        sql, _ = dashboard.feed_rank_sql({}, exclude_unpaid=True)
        self.assertIn(f"pay_kind IS NOT NULL THEN {dashboard.RANK_UNPAID}", sql)


class ExactThenSimilar(unittest.TestCase):
    """Exact matches (field within its parent, a place named) lead; a full-width card marks
    where the similar roles start, so the feed running past the filters never looks broken."""

    def test_exact_is_field_within_parent_and_a_named_place(self):
        sql, params = dashboard.feed_exact_sql({"categories": ["product/tpm"], "cities": ["bengaluru"]})
        self.assertEqual(sql.count("%s"), len(params))
        paths = params[0]
        self.assertIn("product/tpm", paths)
        self.assertIn("product", paths)                    # the parent counts as exact
        self.assertNotIn("business", paths)                # an adjacent field does not
        self.assertTrue(any("bengaluru" in p for p in params[2]))
        self.assertIn("remote", sql)

    def test_a_city_narrows_its_own_country(self):
        # How most profiles read: a city plus the country it is in.
        country_wide = "location_scope,'')) = ANY(%s)"
        sql, params = dashboard._place_match({"cities": ["bangalore"], "location_countries": ["in"]})
        self.assertNotIn(country_wide, sql)                # India as a whole is not the place
        self.assertIn(["%bangalore%", "%bangaluru%", "%bengaluru%"], params)
        # Another country with no city picked still counts whole.
        sql, params = dashboard._place_match({"cities": ["zurich"], "location_countries": ["ch", "be"]})
        self.assertIn(country_wide, sql)
        self.assertIn(["be"], params)
        self.assertEqual(params.count(["ch"]), 1)          # only as Zurich's own country

    def test_a_city_matches_only_inside_its_own_country(self):
        sql, params = dashboard._place_match({"cities": ["cambridge"]})
        self.assertEqual(sql.count("%s"), len(params))
        self.assertIn("uk", params)                        # Cambridge, UK: not Massachusetts
        sql, params = dashboard._place_match({"cities": ["cali"]})
        self.assertTrue(any(isinstance(p, str) and p.startswith("(^|[^a-z])") for p in params))

    def test_nothing_picked_means_no_line_to_draw(self):
        self.assertEqual(dashboard.feed_exact_sql({}), ("", []))
        cur = FakeCursor()
        out = dashboard.build_scored_jobs(cur, "", "", "{}")
        self.assertIsNone(out.exact_total)

    def test_only_a_place_or_only_a_field_still_draws_it(self):
        self.assertNotIn("category_path", dashboard.feed_exact_sql({"cities": ["pune"]})[0])
        self.assertNotIn("location", dashboard.feed_exact_sql({"categories": ["product/tpm"]})[0])

    def test_chips_override_saved_answers(self):
        _, params = dashboard.feed_exact_sql({"categories": ["product/tpm"]}, categories=["finance/ib"])
        self.assertIn("finance/ib", params[0])
        self.assertNotIn("product/tpm", params[0])

    def test_exact_rows_lead_and_are_counted(self):
        cur = FakeCursor()
        out = dashboard.build_scored_jobs(cur, "", "", __import__("json").dumps(RankNotFilter.PREFS))
        self.assertIn("COUNT(*) FILTER (WHERE", cur.sql[0][0])
        self.assertIn("AS is_exact", cur.sql[-1][0])
        self.assertEqual(out.exact_total, 0)

    def test_card_sits_at_the_boundary_in_both_layouts(self):
        import os
        tpl = open(os.path.join(os.path.dirname(dashboard.__file__), "dashboard_template.html"),
                   encoding="utf-8").read()
        self.assertIn("function similarCardHTML(", tpl)
        self.assertIn("Now showing similar jobs you might be interested in", tpl)
        self.assertIn("state.exactTotal = ", tpl)
        self.assertIn('"exact_total": getattr(scored_jobs, "exact_total", None)',
                      __import__("inspect").getsource(dashboard))


class FeedLayouts(unittest.TestCase):
    """Infinite scroll (default) pages through the whole ranked set; Pages is a real pager."""

    @classmethod
    def setUpClass(cls):
        import os
        cls.tpl = open(os.path.join(os.path.dirname(dashboard.__file__), "dashboard_template.html"),
                       encoding="utf-8").read()

    def test_infinite_scroll_is_the_default_and_fetches_the_next_page(self):
        self.assertIn('localStorage.getItem("guaq.feedLayout") === "pages" ? "pages" : "scroll"', self.tpl)
        self.assertIn("fetchNextPage().then(", self.tpl)
        self.assertIn('"&page=" + page', self.tpl)

    def test_pager_has_first_last_five_either_side_and_page_sizes(self):
        i = self.tpl.index("function pagerHTML(){")
        body = self.tpl[i:self.tpl.index("function feedTotal(", i)]
        self.assertIn("cur - 5", body)
        self.assertIn("cur + 5", body)
        self.assertIn("btn(0, \"1\"", body)
        self.assertIn("btn(pages - 1, String(pages)", body)
        self.assertIn("data-pgsize", body)
        self.assertIn("var PAGE_SIZES = [25, 50, 100, 200];", self.tpl)

    def test_layout_card_lives_in_settings(self):
        self.assertIn('el.className = "pf"; el.id = "pfLayout";', self.tpl)
        self.assertIn("renderLayoutCard();", self.tpl)
        self.assertIn('id="setLayoutHost"', self.tpl)

    def test_server_honours_page_and_page_size(self):
        import inspect
        src = inspect.getsource(dashboard)
        self.assertIn('query.get("page_size", [FEED_PAGE])', src)
        self.assertIn("LIMIT %s OFFSET %s", src)


class LoosenLadder(unittest.TestCase):
    """After the exact matches the feed loosens a step at a time, and says so."""

    def test_field_distance_runs_outward_from_the_pick(self):
        import taxonomy
        d = taxonomy.root_distances(["product/tpm"])
        self.assertEqual(d["product"], 0)
        self.assertEqual(d["engineering"], 1)
        self.assertLess(d["finance"], d["healthcare"])

    def test_country_distance_orders_neighbours_before_strangers(self):
        import taxonomy
        d = taxonomy.scope_distances(["india"])
        self.assertEqual(d["bd"], 1)
        self.assertEqual(d["ae"], 2)
        self.assertEqual(d["us"], 3)
        self.assertNotIn("india", d)

    def test_band_and_reason(self):
        self.assertEqual(dashboard.loosen_band(2, 0), (1, "Related field"))
        self.assertEqual(dashboard.loosen_band(0, 2), (1, "Nearby country"))
        self.assertEqual(dashboard.loosen_band(5, 4)[0], 2)
        self.assertEqual(dashboard.loosen_band(0, 0), (1, "Outside some filters"))

    def test_loosen_sql_is_zero_when_nothing_was_picked(self):
        self.assertEqual(dashboard.feed_loosen_sql({}), ("0", [], "0", []))

    def test_each_chip_narrows_the_exact_set(self):
        base = dashboard.feed_exact_sql({"categories": ["product/tpm"]})[0]
        more = dashboard.feed_exact_sql({"categories": ["product/tpm"]}, work_modes=["remote"],
                                        role_types=["new_grad"], org_types=["startup"])[0]
        self.assertGreater(more.count(" AND "), base.count(" AND "))
        self.assertIn("org_type", more)

    def test_feed_orders_by_loosening_after_exact(self):
        import inspect
        self.assertIn("is_exact DESC, loose ASC, rank DESC", inspect.getsource(dashboard.build_scored_jobs))


class NudgeBannerIsReadable(unittest.TestCase):
    def test_banner_uses_defined_theme_colours(self):
        import os, re
        tpl = open(os.path.join(os.path.dirname(dashboard.__file__), "dashboard_template.html"),
                   encoding="utf-8").read()
        css = re.search(r"\.feed-nudge\{[^}]*\}", tpl).group(0)
        # --card / --border were never defined, so the banner fell back to a fixed dark fill
        # under --text, which is near-black in light mode.
        self.assertNotIn("--card", css)
        self.assertNotIn("--border", css)
        self.assertIn("var(--text)", css)
        self.assertIn("var(--lime-soft)", css)



if __name__ == "__main__":
    unittest.main()
