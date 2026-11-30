# Software Engineer 2
New Relic · Bangalore, India
https://job-boards.greenhouse.io/newrelic/jobs/5395056008

At New Relic, we shape the future of intelligent observability, building technology that helps companies understand and optimize their complex systems. We are a collaborative, global team that values curiosity, mutual support, and solving hard technical challenges together. As we grow, we are looking for thoughtful problem-solvers ready to make a real impact.

 That open, forward-thinking approach extends to how we hire. We actively work with modern AI tools every day and support candidates using them to prepare for interviews. To keep our process authentic and fair, please review our Candidate AI Interview Guide to see our general guidelines, including where AI is encouraged and what practices are prohibited before you apply.

 Your opportunity :

 At New Relic, the Production Engineering team is building zero trust infrastructure that secures communication between ~2,400 services across 275+ Kubernetes clusters. The Service-to-Service (S2S) Authentication & Authorization initiative is a foundational, multi-quarter effort to eliminate unauthenticated services at the infra layer without requiring application level changes.

 You'll work at the intersection of Kubernetes internals, network security, and distributed systems by designing and shipping enforcement mechanisms that operate at kernel speed via eBPF, and identity validation mechanisms that handle fleet-wide traffic at scale improving the current security and compliance posture. The engineer is expected to work alongside other teams across Container Fabric, Network Engineering, ELB, and IAM to get it right.

 What you'll do :

- Design and implement Cilium-based L3/L4 network policy enforcement across GP cells, establishing default-deny micro-segmentation without application-layer changes 

- Build and operate the ingress gateway authentication layer (Keycloak + OPA) that validates S2S identity for both intra-cluster and inter-cluster traffic 

- Drive rollout of Kubernetes ServiceAccount identity across service deployables, understand pod level identity in Cilium policy and token auth at the gateway 

- Develop policy pipelines (CI/CD, Egress routing service, Argo workflows) that render per-cluster access controls from allowed callers and declared callees 

- Ramp up quickly on unfamiliar infrastructure going from zero to a working POC in a new domain (CNI plugins, auth systems, gateway config) and extracting signal from experiments under ambiguity, do benchmarking and performance analysis at production scale (100+ node clusters, 8,000+ pods, 800+ services) to validate latency and reliability. 

- Provide technical depth and direction in design discussions and cross-team architecture reviews across CF, NetEng, IAM, and ELB 

- Participate in on-call rotation and instrument everything you build for observability — this infrastructure is in the critical path for all S2S traffic 
 
 This role requires: 

- Auth & identity systems — strong experience with OAuth2/OIDC (client credentials, token exchange, JWKS validation, audience-bound JWTs), and practical knowledge of zero-trust principles 

- Kubernetes networking: deep understanding of CNI plugins, pod networking, ServiceAccounts, RBAC, and admission webhooks, experience debugging network policy behavior in production clusters 

- Cilium/eBPF: experience deploying and operating Cilium as a CNI, writing CiliumNetworkPolicy, and understanding how eBPF programs enforce policy in the kernel datapath 

- Hands-on experience with Keycloak/Okta/Spifee for service identity and access management, configuring realms, OAuth2/OIDC flows, token policies, and integrating with authorization engines (OPA) for fine-grained authn/authz enforcement. 

- Distributed systems at scale: experience operating infrastructure across multi-cluster, multi-region Kubernetes environments; comfort with fleet-wide rollout strategies and incremental migrations 

- Policy-as-config and GitOps: hands-on experience with Argo CD, Terraform, and config pipelines that render infrastructure state from declarative source 

- Envoy / Gloo or similar gateway: experience configuring ingress gateway filter chains, route-level auth, and L7 traffic handling 
 
 Bonus points if you have: 

- Proficiency in Go or Java for building control-plane components, policy renderers, and SDK tooling for backend engineering. 

- Observability: experience in instrumenting infra,metrics, distributed tracing, network-level telemetry using data to validate correctness and behavior 
 
 Please note that visa sponsorship is not available for this position.
 Fostering a diverse, welcoming and inclusive environment is important to us. We work hard to make everyone feel comfortable bringing their best, most authentic selves to work every day. We celebrate our talented Relics’ different backgrounds and abilities, and recognize the different paths they took to reach us – including nontraditional ones. Their experiences and perspectives inspire us to make our products and company the best they can be. We’re looking for people who feel connected to our mission and values, not just candidates who check off all the boxes. 

 If you require a reasonable accommodation to complete any part of the application or recruiting process, please reach out to resume@newrelic.com .

 We believe in empowering all Relics to achieve professional and business success through a flexible workforce model. This model allows us to work in a variety of workplaces that best support our success, including fully office-based, fully remote, or hybrid.

 Our hiring process 

In compliance with applicable law, all persons hired will be required to verify identity and eligibility to work and to complete employment eligibility verification. Note: Our stewardship of the data of thousands of customers means that a criminal background check is required to join New Relic.

We will consider qualified applicants with arrest and conviction records based on individual circumstances and in accordance with applicable law including, but not limited to, the San Francisco Fair Chance Ordinance .

Headhunters and recruitment agencies may not submit resumes/CVs through this website or directly to managers. New Relic does not accept unsolicited headhunter and agency resumes, and will not pay fees to any third-party agency or company that does not have a signed agreement with New Relic.

 New Relic develops and distributes encryption software and technology that complies with U.S. export controls and licensing requirements. Certain New Relic roles require candidates to pass an export compliance assessment as a condition of employment in any global location. If relevant, we will provide more information later in the application process.

 Candidates are evaluated based on qualifications, regardless of race, religion, ethnicity, national origin, sex, sexual orientation, gender expression or identity, age, disability, neurodiversity, veteran or marital status, political viewpoint, or other legally protected characteristics. 

 Review our Applicant Privacy Notice at https://newrelic.com/termsandconditions/applicant-privacy-policy
