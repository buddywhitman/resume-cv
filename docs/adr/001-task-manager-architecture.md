---
type: note
title: "001 task manager architecture"
---

# Architectural Decision Record

## Title: Task Manager Architecture and Tech Stack

## Context
We need to build a high-performance, responsive Task Manager (Kanban board) with user registration/login and task management capability across three stages (Todo, In Progress, Done). The application needs to support Vercel (frontend) and Railway (backend) deployment. We need a modern, beautiful UI without relying on TailwindCSS, using Vanilla CSS styling instead.

## Decision
We decided on a split architecture:
1. **Frontend**: A Single Page Application (SPA) powered by React and built with Vite. It will run on Vercel. Styling will be written from scratch in Vanilla CSS to comply with guidelines, utilising modern CSS features (custom properties, backdrop filters, flexbox/grid, keyframe animations, etc.) to achieve a premium "dark mode glassmorphism" aesthetic.
2. **Backend**: A RESTful API built with Node.js, Express, and TypeScript. It will run on Railway.
3. **Database & ORM**: PostgreSQL database hosted on Neon, managed via Prisma ORM for type-safe database queries.
4. **Authentication**: JSON Web Token (JWT) based authentication. Credentials (passwords) will be hashed using `bcryptjs`. The JWT will be stored in `localStorage` on the client and sent via the `Authorization` header.

## Consequences
- **Development Speed**: The setup provides excellent Developer Experience (DX) with fast Vite builds, TypeScript types shared across the backend, and Prisma for direct DB model mapping.
- **Portability**: Both folders (`frontend/`, `backend/`) are self-contained, allowing easy multi-target deployments (Vercel + Railway) from a single monorepo.
- **Styling Overhead**: Writing Vanilla CSS requires structuring classes and layouts manually, but gives us precise control over styling and animations without additional build tooling.
- **Security**: Password hashing and token validations ensure secure user isolation. Task modification routes will always enforce owner-matching.
