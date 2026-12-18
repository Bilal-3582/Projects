# Security Request Management Portal

A lightweight, locally hosted web application designed to streamline IT security requests through a structured, role-based approval and implementation workflow.

## Overview

The Security Request Portal provides a centralized platform for managing security-related requests between three teams:

- **IT Support:** Creates and submits security requests.
- **InfoSec:** Reviews submitted requests and approves or rejects them.
- **Infra Security:** Executes the approved or rejected decision, records the implementation status, and marks the ticket as completed.

## Workflow

1. IT Support submits a new security request.
2. InfoSec reviews the request and approves or rejects it.
3. Infra Security receives the decision and performs the corresponding enable/disable action.
4. Infra Security records implementation remarks and marks the ticket as completed.

## Key Features

- Role-based access control (RBAC).
- Three dedicated user roles.
- Centralized ticket management.
- Request approval and rejection workflow.
- Implementation tracking.
- Ticket status monitoring.
- Timestamped activity and audit history.
- Dashboard with ticket statistics.
- Search and filtering.
- CSV export.
- SQLite database for persistent local storage.
- Password hashing and session-based authentication.

## Technology Stack

- Python
- HTML5
- CSS3
- SQLite
- Flask (if used by the application)

## Hosting

Designed for local deployment on Windows or Linux servers, with support for access through an organization's internal network.

## Project Objective

To establish a controlled, transparent, and auditable process for managing IT security requests while ensuring that each team can perform only its authorized actions.

## Security Notice

Specify your preferred open-source license before distributing this project.
