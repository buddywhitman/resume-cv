import sys,json;sys.path.insert(0,'.')
import syllabus_parser as sp
r=sp.parse_document(open(sys.argv[1]).read(),'handbook.txt')
for p in r['programmes']:
    print(p['name'],'|',p['level'],p['years'],'|',p['course_count'],'courses',p['semesters'],'| skills',[s['skill'] for s in p['skills']][:12],'| match',[m['id'] for m in p['match']], p['topics'][:3])
print(r['warnings'])
