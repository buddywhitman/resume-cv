# Employed by Guaq AI

Live job search and hiring data in Claude, read from employers' own applicant-tracking systems. Every role links to the employer's own application page.

## What is included

- A connector to the hosted Employed service. You sign in with your Employed account in the browser.
- Skills for job search, building a profile from a resume, tailoring a resume to one role, tracking applications, researching an employer, writing a hiring-market brief, and hiring intelligence for organisation accounts.

## Example prompts

- "Set up my Employed profile from this CV and show my best matches."
- "Find entry-level backend roles in India."
- "Is Stripe hiring in London right now?"

## What it sends and changes

The connector sends the search filters, ids and profile fields Claude chooses, with your sign-in, to the Employed service at jobs.guaqai.me and nowhere else. The service records which tool was called, how long it took and whether it failed.

Search is read-only. The only changes are to your own Employed profile, application tracker and job alerts, when you ask. Nothing applies to jobs or contacts employers. Resume files stay in your conversation. The plugin has no hooks and runs no code on your computer.

Visa sponsorship marked "likely" is an inference from the posting, not a confirmation.

## Troubleshooting

If a tool says your plan does not include it, your account page on the website shows the plan. If the account tools are refused, disconnect the connector and connect it again, approving account access.

## Privacy and support

- [Privacy policy](https://jobs.guaqai.me/privacy-policy)
- [Terms of service](https://jobs.guaqai.me/terms-of-service)
- [Support](https://jobs.guaqai.me/support), or write to support@guaqai.me
- [Documentation](https://jobs.guaqai.me/connectors)

MIT licensed.
