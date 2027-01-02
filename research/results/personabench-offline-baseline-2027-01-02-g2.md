# PersonaBench report

Run 2027-01-02T18:47:59Z · 305 personas · index 5197 rows · recall sample 5197 rows · gold labels 0 · proxy grade g2

| metric | mean | worst cell | target |
|---|---:|---:|---:|
| leak@50 | 0.0101 | 0.4200 | 0.002 |
| recall | 0.9210 | 0.8219 | 0.98 |
| ndcg@20 | 0.8189 | 0.2345 | 0.85 |
| inversions | 16.5046 | 88.8731 | 3.0 |

## Edge personas (grid.EDGES; not in the means above)

| persona | leak@50 | recall | nDCG@20 | inversions | feed |
|---|---:|---:|---:|---:|---:|
| career switcher, 6y software to product, US | 0.000 | 0.909 | 0.845 | 17.4 | 536 |
| cleared citizen, public sector, US | 0.000 | 0.935 | 0.503 | 37.2 | 480 |
| freelancer, media, India | 0.000 | 0.933 | 0.931 | 17.6 | 388 |
| leadership track, 7y engineering, US | 0.000 | 0.910 | 0.574 | 50.7 | 549 |
| needs sponsorship everywhere, final year data, US only | 0.400 | 0.800 | 0.717 | 12.2 | 998 |
| part-time student, hospitality, UK | 0.020 | 0.965 | 1.000 | 2.8 | 476 |
| remote only, design, India | 0.000 | 0.958 | 0.755 | 7.3 | 451 |
| returner after a gap, nursing, part time, Canada | 0.000 | 0.931 | 0.480 | 60.9 | 450 |
| school leaver apprentice, trades, UK | 0.000 | 0.985 | 0.682 | 13.4 | 541 |
| two countries, finance, Germany and UK | 0.000 | 0.947 | 0.670 | 21.0 | 755 |

## First screen (descriptive, not targets)

| measure | mean | highest |
|---|---:|---:|
| age_days_median | 11.18 | 59.50 |
| skill_share@20 | 0.14 | 0.70 |
| max_employer@20 | 4.77 | 19.00 |

## Worst cells

| persona | leak@50 | recall | nDCG@20 | inversions | feed |
|---|---:|---:|---:|---:|---:|
| education:final_year:abroad | 0.420 | 0.870 | 0.775 | 17.2 | 993 |
| edge:needs sponsorship everywhere, final year data, US only | 0.400 | 0.800 | 0.717 | 12.2 | 998 |
| data_ai:new_grad:abroad | 0.300 | 0.857 | 0.714 | 15.6 | 1080 |
| product:student_y2:abroad | 0.200 | 0.871 | 0.924 | 9.1 | 1001 |
| hospitality:student_y2:abroad | 0.180 | 0.847 | 0.833 | 2.1 | 881 |
| product:final_year:abroad | 0.160 | 0.902 | 0.976 | 2.7 | 983 |
| people:new_grad:abroad | 0.120 | 0.849 | 0.572 | 11.8 | 1023 |
| design:final_year:abroad | 0.120 | 0.870 | 0.856 | 9.0 | 993 |
| product:new_grad:abroad | 0.120 | 0.896 | 0.888 | 7.4 | 968 |
| public:student_y2:abroad | 0.100 | 0.866 | 0.946 | 6.2 | 953 |
| finance:student_y2:abroad | 0.100 | 0.901 | 0.438 | 15.1 | 943 |
| hospitality:final_year:abroad | 0.080 | 0.896 | 0.943 | 1.4 | 1003 |
| design:new_grad:abroad | 0.060 | 0.890 | 0.739 | 6.7 | 933 |
| business:student_y2:home | 0.040 | 0.827 | 0.602 | 33.6 | 184 |
| business:student_y2:offfield | 0.040 | 0.835 | 0.602 | 36.0 | 188 |
| business:student_y2:abroad | 0.040 | 0.851 | 0.823 | 15.5 | 909 |
| design:final_year:home | 0.040 | 0.869 | 0.742 | 41.9 | 275 |
| design:final_year:offfield | 0.040 | 0.880 | 0.742 | 45.4 | 297 |
| trades:new_grad:abroad | 0.040 | 0.882 | 0.921 | 7.0 | 1003 |
| business:final_year:home | 0.040 | 0.886 | 0.940 | 5.5 | 238 |
| business:final_year:offfield | 0.040 | 0.887 | 0.940 | 5.7 | 245 |
| trades:final_year:abroad | 0.040 | 0.890 | 0.386 | 20.0 | 920 |
| operations:student_y2:abroad | 0.040 | 0.893 | 0.723 | 7.5 | 1011 |
| trades:student_y2:abroad | 0.040 | 0.896 | 0.608 | 4.2 | 895 |
| finance:final_year:abroad | 0.040 | 0.896 | 0.879 | 7.1 | 968 |

## Most common leak reasons

- 42 × not authorised in ['uk']
- 21 × not authorised in ['sg']
- 19 × years 2 > 1+0
- 16 × not authorised in ['de']
- 15 × not authorised in ['ae']
- 13 × not authorised in ['us']
- 8 × not authorised in ['ph']
- 3 × not authorised in ['nl']
- 3 × not authorised in ['hk', 'sg']
- 2 × not authorised in ['india']
- 1 × not authorised in ['fr', 'uk']
- 1 × senior title for a student
