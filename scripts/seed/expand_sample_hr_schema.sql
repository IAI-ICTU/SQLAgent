-- Expand the sample HR / project-tracking database with richer business tables.
-- Safe to run multiple times. Run after sample_hr.sql and enrich_sample_hr.sql
-- for the fullest dataset.
--
-- Example:
--   psql -h localhost -p 5433 -U postgres -d sql_agents -f scripts/seed/expand_sample_hr_schema.sql

BEGIN;

CREATE TABLE IF NOT EXISTS offices (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL UNIQUE,
    city        VARCHAR(100) NOT NULL,
    country     VARCHAR(100) NOT NULL,
    opened_on   DATE NOT NULL,
    capacity    INTEGER NOT NULL CHECK (capacity >= 0)
);

CREATE TABLE IF NOT EXISTS department_offices (
    department_id   INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    office_id       INTEGER NOT NULL REFERENCES offices(id) ON DELETE CASCADE,
    primary_office  BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (department_id, office_id)
);

CREATE TABLE IF NOT EXISTS job_levels (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(20) NOT NULL UNIQUE,
    title       VARCHAR(100) NOT NULL,
    min_salary  NUMERIC(10, 2) NOT NULL,
    max_salary  NUMERIC(10, 2) NOT NULL,
    CHECK (min_salary <= max_salary)
);

CREATE TABLE IF NOT EXISTS employee_profiles (
    employee_id       INTEGER PRIMARY KEY REFERENCES employees(id) ON DELETE CASCADE,
    job_level_id      INTEGER REFERENCES job_levels(id),
    office_id         INTEGER REFERENCES offices(id),
    employment_type   VARCHAR(30) NOT NULL CHECK (employment_type IN ('full_time', 'part_time', 'contractor', 'intern')),
    work_location     VARCHAR(30) NOT NULL CHECK (work_location IN ('office', 'hybrid', 'remote')),
    phone             VARCHAR(40),
    personal_email    VARCHAR(200),
    updated_on        DATE NOT NULL DEFAULT CURRENT_DATE
);

CREATE TABLE IF NOT EXISTS skills (
    id        SERIAL PRIMARY KEY,
    name      VARCHAR(100) NOT NULL UNIQUE,
    category  VARCHAR(80) NOT NULL
);

CREATE TABLE IF NOT EXISTS employee_skills (
    employee_id    INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    skill_id       INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    proficiency    INTEGER NOT NULL CHECK (proficiency BETWEEN 1 AND 5),
    last_used_on   DATE,
    PRIMARY KEY (employee_id, skill_id)
);

CREATE TABLE IF NOT EXISTS clients (
    id                SERIAL PRIMARY KEY,
    name              VARCHAR(150) NOT NULL UNIQUE,
    industry          VARCHAR(100) NOT NULL,
    country           VARCHAR(100) NOT NULL,
    tier              VARCHAR(30) NOT NULL CHECK (tier IN ('strategic', 'growth', 'standard')),
    account_owner_id  INTEGER REFERENCES employees(id)
);

CREATE TABLE IF NOT EXISTS client_contacts (
    id          SERIAL PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    full_name   VARCHAR(150) NOT NULL,
    email       VARCHAR(200) NOT NULL UNIQUE,
    title       VARCHAR(120) NOT NULL,
    phone       VARCHAR(40),
    is_primary  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS project_clients (
    project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    client_id       INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    contract_value  NUMERIC(12, 2) NOT NULL DEFAULT 0,
    billable        BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (project_id, client_id)
);

CREATE TABLE IF NOT EXISTS project_milestones (
    id             SERIAL PRIMARY KEY,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name           VARCHAR(160) NOT NULL,
    due_date       DATE NOT NULL,
    completed_on   DATE,
    status         VARCHAR(30) NOT NULL CHECK (status IN ('planned', 'in_progress', 'done', 'blocked')),
    UNIQUE (project_id, name)
);

CREATE TABLE IF NOT EXISTS project_sprints (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name        VARCHAR(120) NOT NULL,
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    status      VARCHAR(30) NOT NULL CHECK (status IN ('planned', 'active', 'closed')),
    UNIQUE (project_id, name),
    CHECK (start_date <= end_date)
);

CREATE TABLE IF NOT EXISTS project_risks (
    id              SERIAL PRIMARY KEY,
    project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title           VARCHAR(180) NOT NULL,
    severity        VARCHAR(20) NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    status          VARCHAR(30) NOT NULL CHECK (status IN ('open', 'mitigated', 'accepted', 'closed')),
    owner_id        INTEGER REFERENCES employees(id),
    identified_on   DATE NOT NULL,
    UNIQUE (project_id, title)
);

CREATE TABLE IF NOT EXISTS time_entries (
    id            SERIAL PRIMARY KEY,
    employee_id   INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    work_date     DATE NOT NULL,
    hours         NUMERIC(4, 2) NOT NULL CHECK (hours BETWEEN 0 AND 24),
    category      VARCHAR(30) NOT NULL CHECK (category IN ('delivery', 'meeting', 'research', 'support', 'admin')),
    notes         VARCHAR(240),
    UNIQUE (employee_id, project_id, work_date, category)
);

CREATE TABLE IF NOT EXISTS invoices (
    id              SERIAL PRIMARY KEY,
    client_id       INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    invoice_number  VARCHAR(40) NOT NULL UNIQUE,
    issued_on       DATE NOT NULL,
    due_on          DATE NOT NULL,
    paid_on         DATE,
    amount          NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    status          VARCHAR(30) NOT NULL CHECK (status IN ('draft', 'open', 'paid', 'overdue', 'void')),
    CHECK (issued_on <= due_on)
);

CREATE TABLE IF NOT EXISTS payments (
    id          SERIAL PRIMARY KEY,
    invoice_id  INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    paid_on     DATE NOT NULL,
    amount      NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    method      VARCHAR(30) NOT NULL CHECK (method IN ('bank_transfer', 'card', 'cash', 'wire')),
    reference   VARCHAR(80) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS vendors (
    id           SERIAL PRIMARY KEY,
    name         VARCHAR(150) NOT NULL UNIQUE,
    category     VARCHAR(100) NOT NULL,
    country      VARCHAR(100) NOT NULL,
    risk_rating  VARCHAR(20) NOT NULL CHECK (risk_rating IN ('low', 'medium', 'high'))
);

CREATE TABLE IF NOT EXISTS contracts (
    id                   SERIAL PRIMARY KEY,
    contract_number      VARCHAR(50) NOT NULL UNIQUE,
    vendor_id            INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    owner_department_id  INTEGER REFERENCES departments(id),
    start_date           DATE NOT NULL,
    end_date             DATE NOT NULL,
    annual_value         NUMERIC(12, 2) NOT NULL CHECK (annual_value >= 0),
    status               VARCHAR(30) NOT NULL CHECK (status IN ('active', 'expired', 'renewing', 'terminated')),
    CHECK (start_date <= end_date)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id             SERIAL PRIMARY KEY,
    po_number      VARCHAR(50) NOT NULL UNIQUE,
    vendor_id      INTEGER NOT NULL REFERENCES vendors(id),
    department_id  INTEGER REFERENCES departments(id),
    requested_by   INTEGER REFERENCES employees(id),
    ordered_on     DATE NOT NULL,
    amount         NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    status         VARCHAR(30) NOT NULL CHECK (status IN ('requested', 'approved', 'received', 'cancelled'))
);

CREATE TABLE IF NOT EXISTS assets (
    id             SERIAL PRIMARY KEY,
    asset_tag      VARCHAR(50) NOT NULL UNIQUE,
    assigned_to    INTEGER REFERENCES employees(id),
    office_id      INTEGER REFERENCES offices(id),
    asset_type     VARCHAR(30) NOT NULL CHECK (asset_type IN ('laptop', 'monitor', 'phone', 'server', 'peripheral')),
    model          VARCHAR(120) NOT NULL,
    purchased_on   DATE NOT NULL,
    status         VARCHAR(30) NOT NULL CHECK (status IN ('available', 'assigned', 'repair', 'retired'))
);

CREATE TABLE IF NOT EXISTS expense_reports (
    id             SERIAL PRIMARY KEY,
    report_number  VARCHAR(50) NOT NULL UNIQUE,
    employee_id    INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    submitted_on   DATE NOT NULL,
    total_amount   NUMERIC(10, 2) NOT NULL CHECK (total_amount >= 0),
    status         VARCHAR(30) NOT NULL CHECK (status IN ('submitted', 'approved', 'reimbursed', 'rejected')),
    approver_id    INTEGER REFERENCES employees(id)
);

CREATE TABLE IF NOT EXISTS travel_requests (
    id              SERIAL PRIMARY KEY,
    request_number  VARCHAR(50) NOT NULL UNIQUE,
    employee_id     INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    destination     VARCHAR(120) NOT NULL,
    purpose         VARCHAR(180) NOT NULL,
    departure_date  DATE NOT NULL,
    return_date     DATE NOT NULL,
    estimated_cost  NUMERIC(10, 2) NOT NULL CHECK (estimated_cost >= 0),
    status          VARCHAR(30) NOT NULL CHECK (status IN ('requested', 'approved', 'completed', 'cancelled')),
    CHECK (departure_date <= return_date)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id              SERIAL PRIMARY KEY,
    request_number  VARCHAR(50) NOT NULL UNIQUE,
    employee_id     INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    leave_type      VARCHAR(30) NOT NULL CHECK (leave_type IN ('annual', 'sick', 'unpaid', 'parental')),
    start_date      DATE NOT NULL,
    end_date        DATE NOT NULL,
    status          VARCHAR(30) NOT NULL CHECK (status IN ('requested', 'approved', 'rejected', 'cancelled')),
    approver_id     INTEGER REFERENCES employees(id),
    CHECK (start_date <= end_date)
);

CREATE TABLE IF NOT EXISTS performance_reviews (
    id            SERIAL PRIMARY KEY,
    employee_id   INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    reviewer_id   INTEGER REFERENCES employees(id),
    period        VARCHAR(20) NOT NULL,
    rating        NUMERIC(3, 2) CHECK (rating BETWEEN 1 AND 5),
    submitted_on  DATE NOT NULL,
    summary       VARCHAR(240),
    UNIQUE (employee_id, period)
);

CREATE TABLE IF NOT EXISTS compensation_events (
    id            SERIAL PRIMARY KEY,
    employee_id   INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    event_type    VARCHAR(30) NOT NULL CHECK (event_type IN ('raise', 'bonus', 'adjustment')),
    effective_on  DATE NOT NULL,
    amount_delta  NUMERIC(10, 2) NOT NULL,
    reason        VARCHAR(180) NOT NULL,
    UNIQUE (employee_id, event_type, effective_on)
);

CREATE TABLE IF NOT EXISTS training_courses (
    id              SERIAL PRIMARY KEY,
    code            VARCHAR(40) NOT NULL UNIQUE,
    title           VARCHAR(160) NOT NULL,
    provider        VARCHAR(120) NOT NULL,
    category        VARCHAR(80) NOT NULL,
    duration_hours  NUMERIC(5, 2) NOT NULL CHECK (duration_hours > 0)
);

CREATE TABLE IF NOT EXISTS course_enrollments (
    employee_id   INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    course_id     INTEGER NOT NULL REFERENCES training_courses(id) ON DELETE CASCADE,
    enrolled_on   DATE NOT NULL,
    completed_on  DATE,
    score         NUMERIC(5, 2) CHECK (score BETWEEN 0 AND 100),
    status        VARCHAR(30) NOT NULL CHECK (status IN ('enrolled', 'completed', 'failed')),
    PRIMARY KEY (employee_id, course_id)
);

CREATE TABLE IF NOT EXISTS support_tickets (
    id                    SERIAL PRIMARY KEY,
    ticket_number         VARCHAR(50) NOT NULL UNIQUE,
    client_id             INTEGER REFERENCES clients(id),
    project_id            INTEGER REFERENCES projects(id),
    opened_by_contact_id  INTEGER REFERENCES client_contacts(id),
    owner_id              INTEGER REFERENCES employees(id),
    priority              VARCHAR(20) NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status                VARCHAR(30) NOT NULL CHECK (status IN ('open', 'pending', 'resolved', 'closed')),
    opened_at             TIMESTAMP NOT NULL,
    closed_at             TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ticket_comments (
    id                  SERIAL PRIMARY KEY,
    ticket_id           INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
    author_employee_id  INTEGER REFERENCES employees(id),
    body                VARCHAR(400) NOT NULL,
    created_at          TIMESTAMP NOT NULL,
    UNIQUE (ticket_id, author_employee_id, created_at)
);

CREATE TABLE IF NOT EXISTS okrs (
    id             SERIAL PRIMARY KEY,
    department_id  INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    owner_id       INTEGER REFERENCES employees(id),
    quarter        VARCHAR(10) NOT NULL,
    objective      VARCHAR(200) NOT NULL,
    status         VARCHAR(30) NOT NULL CHECK (status IN ('draft', 'active', 'completed', 'at_risk')),
    UNIQUE (department_id, quarter, objective)
);

CREATE TABLE IF NOT EXISTS key_results (
    id             SERIAL PRIMARY KEY,
    okr_id         INTEGER NOT NULL REFERENCES okrs(id) ON DELETE CASCADE,
    metric_name    VARCHAR(160) NOT NULL,
    target_value   NUMERIC(12, 2) NOT NULL,
    current_value  NUMERIC(12, 2) NOT NULL,
    unit           VARCHAR(40) NOT NULL,
    UNIQUE (okr_id, metric_name)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id           SERIAL PRIMARY KEY,
    event_key    VARCHAR(80) NOT NULL UNIQUE,
    actor_id     INTEGER REFERENCES employees(id),
    entity_type  VARCHAR(80) NOT NULL,
    entity_id    INTEGER,
    action       VARCHAR(80) NOT NULL,
    occurred_at  TIMESTAMP NOT NULL,
    metadata     JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_employee_profiles_job_level ON employee_profiles(job_level_id);
CREATE INDEX IF NOT EXISTS idx_employee_profiles_office ON employee_profiles(office_id);
CREATE INDEX IF NOT EXISTS idx_employee_skills_skill ON employee_skills(skill_id);
CREATE INDEX IF NOT EXISTS idx_project_clients_client ON project_clients(client_id);
CREATE INDEX IF NOT EXISTS idx_time_entries_project_date ON time_entries(project_id, work_date);
CREATE INDEX IF NOT EXISTS idx_invoices_client_status ON invoices(client_id, status);
CREATE INDEX IF NOT EXISTS idx_support_tickets_status ON support_tickets(status, priority);
CREATE INDEX IF NOT EXISTS idx_audit_events_entity ON audit_events(entity_type, entity_id);

WITH rows(name, city, country, opened_on, capacity) AS (
  VALUES
    ('HCMC Headquarters', 'Ho Chi Minh City', 'Vietnam', '2018-01-15'::date, 220),
    ('Hanoi Studio', 'Hanoi', 'Vietnam', '2019-07-01'::date, 95),
    ('Da Nang Hub', 'Da Nang', 'Vietnam', '2020-03-20'::date, 80),
    ('Singapore Office', 'Singapore', 'Singapore', '2021-05-10'::date, 70),
    ('Remote APAC', 'Remote', 'Multiple', '2022-01-01'::date, 500),
    ('Can Tho Satellite', 'Can Tho', 'Vietnam', '2023-04-18'::date, 35),
    ('Kuala Lumpur Pod', 'Kuala Lumpur', 'Malaysia', '2024-02-05'::date, 45)
)
INSERT INTO offices (name, city, country, opened_on, capacity)
SELECT name, city, country, opened_on, capacity
FROM rows
ON CONFLICT (name) DO UPDATE
SET city = EXCLUDED.city,
    country = EXCLUDED.country,
    opened_on = EXCLUDED.opened_on,
    capacity = EXCLUDED.capacity;

WITH rows(code, title, min_salary, max_salary) AS (
  VALUES
    ('L1', 'Associate', 1800.00, 2800.00),
    ('L2', 'Specialist', 2500.00, 3800.00),
    ('L3', 'Senior Specialist', 3400.00, 5200.00),
    ('L4', 'Lead', 4600.00, 7200.00),
    ('L5', 'Principal', 6500.00, 9800.00),
    ('M1', 'Manager', 4200.00, 7500.00),
    ('M2', 'Director', 7200.00, 12500.00)
)
INSERT INTO job_levels (code, title, min_salary, max_salary)
SELECT code, title, min_salary, max_salary
FROM rows
ON CONFLICT (code) DO UPDATE
SET title = EXCLUDED.title,
    min_salary = EXCLUDED.min_salary,
    max_salary = EXCLUDED.max_salary;

WITH rows(department_name, office_name, primary_office) AS (
  VALUES
    ('Engineering', 'HCMC Headquarters', TRUE),
    ('Engineering', 'Remote APAC', FALSE),
    ('Design', 'Hanoi Studio', TRUE),
    ('Sales', 'Da Nang Hub', TRUE),
    ('Sales', 'Singapore Office', FALSE),
    ('Operations', 'HCMC Headquarters', TRUE),
    ('Data', 'HCMC Headquarters', TRUE),
    ('Marketing', 'Hanoi Studio', TRUE),
    ('Customer Success', 'Da Nang Hub', TRUE),
    ('Customer Success', 'Remote APAC', FALSE),
    ('Finance', 'HCMC Headquarters', TRUE),
    ('People', 'Hanoi Studio', TRUE),
    ('Product', 'Singapore Office', TRUE),
    ('Product', 'Remote APAC', FALSE)
)
INSERT INTO department_offices (department_id, office_id, primary_office)
SELECT d.id, o.id, rows.primary_office
FROM rows
JOIN departments d ON d.name = rows.department_name
JOIN offices o ON o.name = rows.office_name
ON CONFLICT (department_id, office_id) DO UPDATE
SET primary_office = EXCLUDED.primary_office;

WITH rows(email, level_code, office_name, employment_type, work_location, phone, personal_email) AS (
  VALUES
    ('alice@example.com', 'M1', 'HCMC Headquarters', 'full_time', 'hybrid', '+84-28-5550-0101', 'alice.nguyen.personal@example.net'),
    ('bao@example.com', 'L3', 'HCMC Headquarters', 'full_time', 'office', '+84-28-5550-0102', 'bao.tran.personal@example.net'),
    ('chi@example.com', 'L2', 'Remote APAC', 'full_time', 'remote', '+84-28-5550-0103', 'chi.le.personal@example.net'),
    ('david@example.com', 'M1', 'Hanoi Studio', 'full_time', 'hybrid', '+84-24-5550-0104', 'david.pham.personal@example.net'),
    ('emily@example.com', 'L2', 'Hanoi Studio', 'full_time', 'office', '+84-24-5550-0105', 'emily.vu.personal@example.net'),
    ('frank@example.com', 'M1', 'Da Nang Hub', 'full_time', 'hybrid', '+84-236-5550-0106', 'frank.hoang.personal@example.net'),
    ('hoa@example.com', 'M1', 'HCMC Headquarters', 'full_time', 'office', '+84-28-5550-0108', 'hoa.ly.personal@example.net'),
    ('nhi.phan@example.com', 'M1', 'HCMC Headquarters', 'full_time', 'hybrid', '+84-28-5550-0110', 'nhi.phan.personal@example.net'),
    ('quang.nguyen@example.com', 'M1', 'Hanoi Studio', 'full_time', 'hybrid', '+84-24-5550-0111', 'quang.nguyen.personal@example.net'),
    ('sara.tran@example.com', 'M1', 'Da Nang Hub', 'full_time', 'office', '+84-236-5550-0112', 'sara.tran.personal@example.net'),
    ('tuan.vo@example.com', 'M1', 'HCMC Headquarters', 'full_time', 'office', '+84-28-5550-0113', 'tuan.vo.personal@example.net'),
    ('linh.dang@example.com', 'M1', 'Hanoi Studio', 'full_time', 'hybrid', '+84-24-5550-0114', 'linh.dang.personal@example.net'),
    ('omar.le@example.com', 'M1', 'Singapore Office', 'full_time', 'hybrid', '+65-5550-0115', 'omar.le.personal@example.net'),
    ('mai.truong@example.com', 'L3', 'HCMC Headquarters', 'full_time', 'hybrid', '+84-28-5550-0116', 'mai.truong.personal@example.net'),
    ('hieu.dang@example.com', 'L3', 'Remote APAC', 'full_time', 'remote', '+84-28-5550-0117', 'hieu.dang.personal@example.net'),
    ('ivy.tran@example.com', 'L3', 'Singapore Office', 'full_time', 'hybrid', '+65-5550-0118', 'ivy.tran.personal@example.net'),
    ('leo.nguyen@example.com', 'L2', 'Remote APAC', 'full_time', 'remote', '+84-28-5550-0119', 'leo.nguyen.personal@example.net'),
    ('nam.hoang@example.com', 'L3', 'Da Nang Hub', 'full_time', 'office', '+84-236-5550-0120', 'nam.hoang.personal@example.net'),
    ('rita.le@example.com', 'L3', 'Da Nang Hub', 'full_time', 'hybrid', '+84-236-5550-0121', 'rita.le.personal@example.net'),
    ('victor.pham@example.com', 'L3', 'HCMC Headquarters', 'full_time', 'office', '+84-28-5550-0122', 'victor.pham.personal@example.net'),
    ('grace.nguyen@example.com', 'L2', 'Hanoi Studio', 'full_time', 'office', '+84-24-5550-0123', 'grace.nguyen.personal@example.net'),
    ('lara.bui@example.com', 'L2', 'Remote APAC', 'part_time', 'remote', '+84-28-5550-0124', 'lara.bui.personal@example.net')
)
INSERT INTO employee_profiles (employee_id, job_level_id, office_id, employment_type, work_location, phone, personal_email, updated_on)
SELECT e.id, jl.id, o.id, rows.employment_type, rows.work_location, rows.phone, rows.personal_email, '2026-05-01'::date
FROM rows
JOIN employees e ON e.email = rows.email
JOIN job_levels jl ON jl.code = rows.level_code
JOIN offices o ON o.name = rows.office_name
ON CONFLICT (employee_id) DO UPDATE
SET job_level_id = EXCLUDED.job_level_id,
    office_id = EXCLUDED.office_id,
    employment_type = EXCLUDED.employment_type,
    work_location = EXCLUDED.work_location,
    phone = EXCLUDED.phone,
    personal_email = EXCLUDED.personal_email,
    updated_on = EXCLUDED.updated_on;

WITH rows(name, category) AS (
  VALUES
    ('SQL', 'Data'),
    ('PostgreSQL', 'Data'),
    ('Data Modeling', 'Data'),
    ('Airflow', 'Data'),
    ('dbt', 'Data'),
    ('Python', 'Engineering'),
    ('Node.js', 'Engineering'),
    ('React', 'Engineering'),
    ('API Design', 'Engineering'),
    ('Kubernetes', 'Infrastructure'),
    ('Security Review', 'Infrastructure'),
    ('Tableau', 'Analytics'),
    ('Financial Modeling', 'Finance'),
    ('Salesforce', 'Sales'),
    ('Account Management', 'Sales'),
    ('Customer Support', 'Support'),
    ('Figma', 'Design'),
    ('UX Research', 'Design'),
    ('Product Strategy', 'Product'),
    ('Experimentation', 'Product'),
    ('Copywriting', 'Marketing'),
    ('SEO', 'Marketing'),
    ('Recruiting', 'People'),
    ('Payroll', 'People'),
    ('Project Management', 'Operations')
)
INSERT INTO skills (name, category)
SELECT name, category
FROM rows
ON CONFLICT (name) DO UPDATE
SET category = EXCLUDED.category;

WITH rows(email, skill_name, proficiency, last_used_on) AS (
  VALUES
    ('alice@example.com', 'API Design', 5, '2026-04-20'::date),
    ('alice@example.com', 'PostgreSQL', 4, '2026-04-22'::date),
    ('bao@example.com', 'Node.js', 4, '2026-04-18'::date),
    ('bao@example.com', 'PostgreSQL', 3, '2026-04-15'::date),
    ('chi@example.com', 'Python', 4, '2026-03-29'::date),
    ('chi@example.com', 'API Design', 3, '2026-04-08'::date),
    ('david@example.com', 'Figma', 5, '2026-04-21'::date),
    ('david@example.com', 'UX Research', 4, '2026-04-10'::date),
    ('nhi.phan@example.com', 'SQL', 5, '2026-04-26'::date),
    ('nhi.phan@example.com', 'Data Modeling', 5, '2026-04-25'::date),
    ('mai.truong@example.com', 'dbt', 4, '2026-04-12'::date),
    ('mai.truong@example.com', 'Airflow', 4, '2026-04-12'::date),
    ('hieu.dang@example.com', 'Python', 5, '2026-04-19'::date),
    ('hieu.dang@example.com', 'Tableau', 4, '2026-04-11'::date),
    ('frank@example.com', 'Account Management', 5, '2026-04-18'::date),
    ('frank@example.com', 'Salesforce', 4, '2026-04-18'::date),
    ('sara.tran@example.com', 'Customer Support', 5, '2026-04-23'::date),
    ('rita.le@example.com', 'Customer Support', 4, '2026-04-20'::date),
    ('omar.le@example.com', 'Product Strategy', 5, '2026-04-24'::date),
    ('ivy.tran@example.com', 'Experimentation', 4, '2026-04-24'::date),
    ('quang.nguyen@example.com', 'Copywriting', 4, '2026-04-17'::date),
    ('grace.nguyen@example.com', 'SEO', 4, '2026-04-15'::date),
    ('tuan.vo@example.com', 'Financial Modeling', 5, '2026-04-22'::date),
    ('linh.dang@example.com', 'Recruiting', 4, '2026-04-09'::date),
    ('linh.dang@example.com', 'Payroll', 3, '2026-03-28'::date),
    ('victor.pham@example.com', 'Project Management', 4, '2026-04-13'::date),
    ('leo.nguyen@example.com', 'React', 4, '2026-04-16'::date),
    ('khoa.do@example.com', 'Kubernetes', 3, '2026-04-02'::date),
    ('minh.pham@example.com', 'Security Review', 4, '2026-04-06'::date)
)
INSERT INTO employee_skills (employee_id, skill_id, proficiency, last_used_on)
SELECT e.id, s.id, rows.proficiency, rows.last_used_on
FROM rows
JOIN employees e ON e.email = rows.email
JOIN skills s ON s.name = rows.skill_name
ON CONFLICT (employee_id, skill_id) DO UPDATE
SET proficiency = EXCLUDED.proficiency,
    last_used_on = EXCLUDED.last_used_on;

WITH rows(name, industry, country, tier, owner_email) AS (
  VALUES
    ('Acme Retail', 'Retail', 'Vietnam', 'strategic', 'frank@example.com'),
    ('Mekong Foods', 'Food and Beverage', 'Vietnam', 'growth', 'nam.hoang@example.com'),
    ('Nimbus Bank', 'Financial Services', 'Singapore', 'strategic', 'frank@example.com'),
    ('Lotus Logistics', 'Logistics', 'Vietnam', 'growth', 'oanh.vo@example.com'),
    ('Pacific Health', 'Healthcare', 'Malaysia', 'standard', 'sara.tran@example.com'),
    ('GreenGrid Energy', 'Energy', 'Thailand', 'growth', 'frank@example.com'),
    ('Aurora Telecom', 'Telecommunications', 'Philippines', 'strategic', 'nam.hoang@example.com'),
    ('BlueRiver Insurance', 'Insurance', 'Singapore', 'standard', 'peter.dang@example.com'),
    ('Vertex Education', 'Education', 'Vietnam', 'standard', 'oanh.vo@example.com'),
    ('Sakura Travel', 'Travel', 'Japan', 'growth', 'sara.tran@example.com')
)
INSERT INTO clients (name, industry, country, tier, account_owner_id)
SELECT rows.name, rows.industry, rows.country, rows.tier, e.id
FROM rows
LEFT JOIN employees e ON e.email = rows.owner_email
ON CONFLICT (name) DO UPDATE
SET industry = EXCLUDED.industry,
    country = EXCLUDED.country,
    tier = EXCLUDED.tier,
    account_owner_id = EXCLUDED.account_owner_id;

WITH rows(client_name, full_name, email, title, phone, is_primary) AS (
  VALUES
    ('Acme Retail', 'Hannah Lee', 'hannah.lee@acmeretail.test', 'Head of Digital', '+84-28-4000-1001', TRUE),
    ('Acme Retail', 'Ray Tan', 'ray.tan@acmeretail.test', 'Finance Manager', '+84-28-4000-1002', FALSE),
    ('Mekong Foods', 'Binh Cao', 'binh.cao@mekongfoods.test', 'Operations Director', '+84-28-4000-1003', TRUE),
    ('Nimbus Bank', 'Clara Wong', 'clara.wong@nimbusbank.test', 'Data Platform Lead', '+65-4000-1004', TRUE),
    ('Nimbus Bank', 'Derek Lim', 'derek.lim@nimbusbank.test', 'Procurement Lead', '+65-4000-1005', FALSE),
    ('Lotus Logistics', 'Mai Pham', 'mai.pham@lotuslogistics.test', 'VP Logistics', '+84-236-4000-1006', TRUE),
    ('Pacific Health', 'Aisha Rahman', 'aisha.rahman@pacifichealth.test', 'Patient Experience Lead', '+60-4000-1007', TRUE),
    ('GreenGrid Energy', 'Somchai Prasert', 'somchai.prasert@greengrid.test', 'Analytics Sponsor', '+66-4000-1008', TRUE),
    ('Aurora Telecom', 'Miguel Santos', 'miguel.santos@auroratelecom.test', 'Network Products Lead', '+63-4000-1009', TRUE),
    ('BlueRiver Insurance', 'Evelyn Koh', 'evelyn.koh@blueriver.test', 'Claims Director', '+65-4000-1010', TRUE),
    ('Vertex Education', 'Trang Le', 'trang.le@vertexedu.test', 'Student Systems Lead', '+84-24-4000-1011', TRUE),
    ('Sakura Travel', 'Kenji Mori', 'kenji.mori@sakuratravel.test', 'Digital Channels Lead', '+81-4000-1012', TRUE)
)
INSERT INTO client_contacts (client_id, full_name, email, title, phone, is_primary)
SELECT c.id, rows.full_name, rows.email, rows.title, rows.phone, rows.is_primary
FROM rows
JOIN clients c ON c.name = rows.client_name
ON CONFLICT (email) DO UPDATE
SET client_id = EXCLUDED.client_id,
    full_name = EXCLUDED.full_name,
    title = EXCLUDED.title,
    phone = EXCLUDED.phone,
    is_primary = EXCLUDED.is_primary;

WITH rows(project_name, client_name, contract_value, billable) AS (
  VALUES
    ('Payments API v2', 'Nimbus Bank', 180000.00, TRUE),
    ('Mobile Redesign', 'Acme Retail', 95000.00, TRUE),
    ('Enterprise Onboarding', 'Lotus Logistics', 125000.00, TRUE),
    ('Internal Ops Dashboard', 'Acme Retail', 25000.00, FALSE),
    ('Data Warehouse Modernization', 'Nimbus Bank', 220000.00, TRUE),
    ('Executive KPI Hub', 'Acme Retail', 78000.00, TRUE),
    ('Churn Prediction Pilot', 'Sakura Travel', 64000.00, TRUE),
    ('Customer Health Score', 'Pacific Health', 88000.00, TRUE),
    ('Support SLA Tracker', 'Lotus Logistics', 52000.00, TRUE),
    ('Campaign Attribution Model', 'Mekong Foods', 73000.00, TRUE),
    ('Product Usage Telemetry', 'Aurora Telecom', 116000.00, TRUE),
    ('Security Hardening Sprint', 'BlueRiver Insurance', 68000.00, TRUE),
    ('Cloud Cost Optimization', 'GreenGrid Energy', 82000.00, TRUE),
    ('Partner Portal Refresh', 'Vertex Education', 54000.00, TRUE),
    ('Checkout Experimentation', 'Acme Retail', 62000.00, TRUE)
)
INSERT INTO project_clients (project_id, client_id, contract_value, billable)
SELECT p.id, c.id, rows.contract_value, rows.billable
FROM rows
JOIN projects p ON p.name = rows.project_name
JOIN clients c ON c.name = rows.client_name
ON CONFLICT (project_id, client_id) DO UPDATE
SET contract_value = EXCLUDED.contract_value,
    billable = EXCLUDED.billable;

WITH rows(project_name, milestone_name, due_date, completed_on, status) AS (
  VALUES
    ('Payments API v2', 'API contract freeze', '2024-02-15'::date, '2024-02-12'::date, 'done'),
    ('Payments API v2', 'Sandbox rollout', '2024-04-01'::date, '2024-04-05'::date, 'done'),
    ('Payments API v2', 'Production launch', '2024-07-15'::date, NULL::date, 'in_progress'),
    ('Data Warehouse Modernization', 'Source inventory', '2024-10-01'::date, '2024-09-27'::date, 'done'),
    ('Data Warehouse Modernization', 'Warehouse migration', '2025-01-15'::date, NULL::date, 'in_progress'),
    ('Data Warehouse Modernization', 'BI certification', '2025-03-01'::date, NULL::date, 'planned'),
    ('Executive KPI Hub', 'Metric catalog', '2024-09-10'::date, '2024-09-06'::date, 'done'),
    ('Executive KPI Hub', 'CEO dashboard review', '2024-11-20'::date, NULL::date, 'in_progress'),
    ('Customer Health Score', 'Model validation', '2025-02-12'::date, NULL::date, 'blocked'),
    ('Support SLA Tracker', 'SLA taxonomy', '2024-12-05'::date, '2024-12-03'::date, 'done'),
    ('Campaign Attribution Model', 'Channel mapping', '2024-08-30'::date, '2024-08-28'::date, 'done'),
    ('Product Usage Telemetry', 'Event taxonomy', '2024-10-10'::date, '2024-10-09'::date, 'done'),
    ('Security Hardening Sprint', 'Threat model', '2024-11-05'::date, '2024-11-04'::date, 'done'),
    ('Cloud Cost Optimization', 'Waste report', '2024-11-18'::date, NULL::date, 'in_progress'),
    ('Checkout Experimentation', 'A/B test launch', '2025-01-22'::date, NULL::date, 'planned')
)
INSERT INTO project_milestones (project_id, name, due_date, completed_on, status)
SELECT p.id, rows.milestone_name, rows.due_date, rows.completed_on, rows.status
FROM rows
JOIN projects p ON p.name = rows.project_name
ON CONFLICT (project_id, name) DO UPDATE
SET due_date = EXCLUDED.due_date,
    completed_on = EXCLUDED.completed_on,
    status = EXCLUDED.status;

WITH rows(project_name, sprint_name, start_date, end_date, status) AS (
  VALUES
    ('Payments API v2', 'Sprint 24.1', '2024-01-15'::date, '2024-01-26'::date, 'closed'),
    ('Payments API v2', 'Sprint 24.2', '2024-01-29'::date, '2024-02-09'::date, 'closed'),
    ('Payments API v2', 'Sprint 24.3', '2024-02-12'::date, '2024-02-23'::date, 'closed'),
    ('Data Warehouse Modernization', 'Ingestion Wave 1', '2024-09-02'::date, '2024-09-13'::date, 'closed'),
    ('Data Warehouse Modernization', 'Ingestion Wave 2', '2024-09-16'::date, '2024-09-27'::date, 'closed'),
    ('Data Warehouse Modernization', 'Semantic Layer', '2024-09-30'::date, '2024-10-11'::date, 'active'),
    ('Product Usage Telemetry', 'Event SDK', '2024-10-01'::date, '2024-10-14'::date, 'closed'),
    ('Product Usage Telemetry', 'Dashboard Beta', '2024-10-15'::date, '2024-10-28'::date, 'active'),
    ('Checkout Experimentation', 'Experiment Setup', '2025-01-06'::date, '2025-01-17'::date, 'planned'),
    ('Partner Portal Refresh', 'Portal Audit', '2024-12-02'::date, '2024-12-13'::date, 'planned')
)
INSERT INTO project_sprints (project_id, name, start_date, end_date, status)
SELECT p.id, rows.sprint_name, rows.start_date, rows.end_date, rows.status
FROM rows
JOIN projects p ON p.name = rows.project_name
ON CONFLICT (project_id, name) DO UPDATE
SET start_date = EXCLUDED.start_date,
    end_date = EXCLUDED.end_date,
    status = EXCLUDED.status;

WITH rows(project_name, title, severity, status, owner_email, identified_on) AS (
  VALUES
    ('Payments API v2', 'Payment provider test window is narrow', 'medium', 'mitigated', 'alice@example.com', '2024-03-01'::date),
    ('Payments API v2', 'Legacy webhook behavior may differ by bank', 'high', 'open', 'bao@example.com', '2024-04-10'::date),
    ('Data Warehouse Modernization', 'Source owners have inconsistent definitions', 'high', 'open', 'nhi.phan@example.com', '2024-09-20'::date),
    ('Data Warehouse Modernization', 'Late access to production replicas', 'medium', 'accepted', 'mai.truong@example.com', '2024-10-04'::date),
    ('Customer Health Score', 'Small labeled churn dataset', 'high', 'open', 'hieu.dang@example.com', '2025-01-15'::date),
    ('Security Hardening Sprint', 'Dependency upgrade breaks internal SDK', 'critical', 'mitigated', 'minh.pham@example.com', '2024-11-02'::date),
    ('Cloud Cost Optimization', 'Rightsizing recommendation may affect peak traffic', 'medium', 'open', 'victor.pham@example.com', '2024-11-14'::date),
    ('Campaign Attribution Model', 'UTM taxonomy drift', 'low', 'closed', 'grace.nguyen@example.com', '2024-08-18'::date),
    ('Partner Portal Refresh', 'Client branding assets delayed', 'medium', 'open', 'ivy.tran@example.com', '2024-12-01'::date),
    ('Checkout Experimentation', 'Experiment sample size below forecast', 'medium', 'open', 'leo.nguyen@example.com', '2025-01-09'::date)
)
INSERT INTO project_risks (project_id, title, severity, status, owner_id, identified_on)
SELECT p.id, rows.title, rows.severity, rows.status, e.id, rows.identified_on
FROM rows
JOIN projects p ON p.name = rows.project_name
LEFT JOIN employees e ON e.email = rows.owner_email
ON CONFLICT (project_id, title) DO UPDATE
SET severity = EXCLUDED.severity,
    status = EXCLUDED.status,
    owner_id = EXCLUDED.owner_id,
    identified_on = EXCLUDED.identified_on;

WITH rows(email, project_name, work_date, hours, category, notes) AS (
  VALUES
    ('alice@example.com', 'Payments API v2', '2024-04-01'::date, 5.50, 'delivery', 'Reviewed settlement flow'),
    ('bao@example.com', 'Payments API v2', '2024-04-01'::date, 7.25, 'delivery', 'Implemented webhook retry'),
    ('chi@example.com', 'Payments API v2', '2024-04-02'::date, 6.00, 'research', 'Bank sandbox behavior analysis'),
    ('nhi.phan@example.com', 'Data Warehouse Modernization', '2024-10-01'::date, 6.50, 'delivery', 'Modeled finance marts'),
    ('mai.truong@example.com', 'Data Warehouse Modernization', '2024-10-01'::date, 7.00, 'delivery', 'Built dbt staging models'),
    ('hieu.dang@example.com', 'Data Warehouse Modernization', '2024-10-02'::date, 4.00, 'meeting', 'Source owner alignment'),
    ('ivy.tran@example.com', 'Product Usage Telemetry', '2024-10-15'::date, 6.00, 'delivery', 'Defined event metrics'),
    ('leo.nguyen@example.com', 'Product Usage Telemetry', '2024-10-15'::date, 7.50, 'delivery', 'Implemented frontend tracking'),
    ('frank@example.com', 'Enterprise Onboarding', '2024-06-05'::date, 3.00, 'meeting', 'Client steering call'),
    ('nam.hoang@example.com', 'Enterprise Onboarding', '2024-06-05'::date, 5.00, 'support', 'Prepared client training'),
    ('sara.tran@example.com', 'Customer Health Score', '2025-01-20'::date, 4.50, 'meeting', 'Success criteria workshop'),
    ('rita.le@example.com', 'Customer Health Score', '2025-01-21'::date, 6.25, 'support', 'Feedback tagging audit'),
    ('victor.pham@example.com', 'Cloud Cost Optimization', '2024-11-20'::date, 6.75, 'delivery', 'Rightsizing analysis'),
    ('wendy.tran@example.com', 'Cloud Cost Optimization', '2024-11-20'::date, 5.50, 'admin', 'Cost allocation cleanup'),
    ('grace.nguyen@example.com', 'Campaign Attribution Model', '2024-08-22'::date, 6.00, 'delivery', 'Channel mapping QA'),
    ('quang.nguyen@example.com', 'Campaign Attribution Model', '2024-08-22'::date, 3.50, 'meeting', 'Budget review'),
    ('minh.pham@example.com', 'Security Hardening Sprint', '2024-11-04'::date, 7.00, 'delivery', 'Dependency inventory'),
    ('khoa.do@example.com', 'Security Hardening Sprint', '2024-11-05'::date, 6.50, 'delivery', 'Kubernetes policy checks'),
    ('omar.le@example.com', 'Checkout Experimentation', '2025-01-10'::date, 4.00, 'meeting', 'Hypothesis review'),
    ('leo.nguyen@example.com', 'Checkout Experimentation', '2025-01-10'::date, 5.75, 'delivery', 'Experiment flag wiring')
)
INSERT INTO time_entries (employee_id, project_id, work_date, hours, category, notes)
SELECT e.id, p.id, rows.work_date, rows.hours, rows.category, rows.notes
FROM rows
JOIN employees e ON e.email = rows.email
JOIN projects p ON p.name = rows.project_name
ON CONFLICT (employee_id, project_id, work_date, category) DO UPDATE
SET hours = EXCLUDED.hours,
    notes = EXCLUDED.notes;

WITH rows(client_name, invoice_number, issued_on, due_on, paid_on, amount, status) AS (
  VALUES
    ('Nimbus Bank', 'INV-2024-0001', '2024-03-01'::date, '2024-03-31'::date, '2024-03-20'::date, 45000.00, 'paid'),
    ('Nimbus Bank', 'INV-2024-0002', '2024-06-01'::date, '2024-06-30'::date, NULL::date, 52000.00, 'open'),
    ('Acme Retail', 'INV-2024-0003', '2024-04-15'::date, '2024-05-15'::date, '2024-05-10'::date, 38000.00, 'paid'),
    ('Lotus Logistics', 'INV-2024-0004', '2024-06-10'::date, '2024-07-10'::date, NULL::date, 41000.00, 'overdue'),
    ('Mekong Foods', 'INV-2024-0005', '2024-08-01'::date, '2024-08-31'::date, '2024-08-30'::date, 29500.00, 'paid'),
    ('Pacific Health', 'INV-2025-0006', '2025-01-15'::date, '2025-02-14'::date, NULL::date, 22000.00, 'open'),
    ('Aurora Telecom', 'INV-2024-0007', '2024-10-01'::date, '2024-10-31'::date, '2024-10-29'::date, 58000.00, 'paid'),
    ('GreenGrid Energy', 'INV-2024-0008', '2024-11-01'::date, '2024-12-01'::date, NULL::date, 36000.00, 'open'),
    ('BlueRiver Insurance', 'INV-2024-0009', '2024-11-10'::date, '2024-12-10'::date, NULL::date, 24000.00, 'draft'),
    ('Vertex Education', 'INV-2024-0010', '2024-12-15'::date, '2025-01-14'::date, NULL::date, 18500.00, 'open')
)
INSERT INTO invoices (client_id, invoice_number, issued_on, due_on, paid_on, amount, status)
SELECT c.id, rows.invoice_number, rows.issued_on, rows.due_on, rows.paid_on, rows.amount, rows.status
FROM rows
JOIN clients c ON c.name = rows.client_name
ON CONFLICT (invoice_number) DO UPDATE
SET client_id = EXCLUDED.client_id,
    issued_on = EXCLUDED.issued_on,
    due_on = EXCLUDED.due_on,
    paid_on = EXCLUDED.paid_on,
    amount = EXCLUDED.amount,
    status = EXCLUDED.status;

WITH rows(invoice_number, paid_on, amount, method, reference) AS (
  VALUES
    ('INV-2024-0001', '2024-03-20'::date, 45000.00, 'wire', 'PAY-NIM-20240320-01'),
    ('INV-2024-0003', '2024-05-10'::date, 38000.00, 'bank_transfer', 'PAY-ACM-20240510-01'),
    ('INV-2024-0005', '2024-08-30'::date, 29500.00, 'bank_transfer', 'PAY-MEK-20240830-01'),
    ('INV-2024-0007', '2024-10-29'::date, 58000.00, 'wire', 'PAY-AUR-20241029-01')
)
INSERT INTO payments (invoice_id, paid_on, amount, method, reference)
SELECT i.id, rows.paid_on, rows.amount, rows.method, rows.reference
FROM rows
JOIN invoices i ON i.invoice_number = rows.invoice_number
ON CONFLICT (reference) DO UPDATE
SET invoice_id = EXCLUDED.invoice_id,
    paid_on = EXCLUDED.paid_on,
    amount = EXCLUDED.amount,
    method = EXCLUDED.method;

WITH rows(name, category, country, risk_rating) AS (
  VALUES
    ('CloudCore Asia', 'Cloud Infrastructure', 'Singapore', 'medium'),
    ('DesignKit Pro', 'Design Software', 'United States', 'low'),
    ('SecureGate Labs', 'Security Audit', 'Vietnam', 'low'),
    ('TalentBridge', 'Recruiting', 'Vietnam', 'medium'),
    ('LedgerWorks', 'Accounting Software', 'Australia', 'low'),
    ('DataPipe Managed Services', 'Data Platform', 'Singapore', 'medium'),
    ('TravelDesk Global', 'Travel Management', 'Malaysia', 'medium'),
    ('OfficeNest Supplies', 'Office Supplies', 'Vietnam', 'low'),
    ('LegalOne Partners', 'Legal Services', 'Vietnam', 'low'),
    ('LegacyHost', 'Legacy Hosting', 'Japan', 'high')
)
INSERT INTO vendors (name, category, country, risk_rating)
SELECT name, category, country, risk_rating
FROM rows
ON CONFLICT (name) DO UPDATE
SET category = EXCLUDED.category,
    country = EXCLUDED.country,
    risk_rating = EXCLUDED.risk_rating;

WITH rows(contract_number, vendor_name, department_name, start_date, end_date, annual_value, status) AS (
  VALUES
    ('CTR-2024-CLOUD-001', 'CloudCore Asia', 'Engineering', '2024-01-01'::date, '2024-12-31'::date, 144000.00, 'active'),
    ('CTR-2024-DESIGN-001', 'DesignKit Pro', 'Design', '2024-02-01'::date, '2025-01-31'::date, 18000.00, 'active'),
    ('CTR-2024-SEC-001', 'SecureGate Labs', 'Engineering', '2024-07-01'::date, '2024-12-31'::date, 42000.00, 'active'),
    ('CTR-2024-HR-001', 'TalentBridge', 'People', '2024-01-15'::date, '2024-12-31'::date, 26000.00, 'renewing'),
    ('CTR-2023-LEGACY-001', 'LegacyHost', 'Operations', '2023-01-01'::date, '2023-12-31'::date, 52000.00, 'expired'),
    ('CTR-2024-DATA-001', 'DataPipe Managed Services', 'Data', '2024-08-01'::date, '2025-07-31'::date, 76000.00, 'active'),
    ('CTR-2024-FIN-001', 'LedgerWorks', 'Finance', '2024-01-01'::date, '2024-12-31'::date, 24000.00, 'active')
)
INSERT INTO contracts (contract_number, vendor_id, owner_department_id, start_date, end_date, annual_value, status)
SELECT rows.contract_number, v.id, d.id, rows.start_date, rows.end_date, rows.annual_value, rows.status
FROM rows
JOIN vendors v ON v.name = rows.vendor_name
LEFT JOIN departments d ON d.name = rows.department_name
ON CONFLICT (contract_number) DO UPDATE
SET vendor_id = EXCLUDED.vendor_id,
    owner_department_id = EXCLUDED.owner_department_id,
    start_date = EXCLUDED.start_date,
    end_date = EXCLUDED.end_date,
    annual_value = EXCLUDED.annual_value,
    status = EXCLUDED.status;

WITH rows(po_number, vendor_name, department_name, requested_by_email, ordered_on, amount, status) AS (
  VALUES
    ('PO-2024-1001', 'CloudCore Asia', 'Engineering', 'alice@example.com', '2024-02-05'::date, 18000.00, 'received'),
    ('PO-2024-1002', 'DesignKit Pro', 'Design', 'david@example.com', '2024-03-12'::date, 6200.00, 'received'),
    ('PO-2024-1003', 'SecureGate Labs', 'Engineering', 'minh.pham@example.com', '2024-07-08'::date, 42000.00, 'approved'),
    ('PO-2024-1004', 'TalentBridge', 'People', 'linh.dang@example.com', '2024-04-20'::date, 9500.00, 'received'),
    ('PO-2024-1005', 'DataPipe Managed Services', 'Data', 'nhi.phan@example.com', '2024-09-01'::date, 28000.00, 'approved'),
    ('PO-2024-1006', 'OfficeNest Supplies', 'Operations', 'hoa@example.com', '2024-05-17'::date, 4300.00, 'received'),
    ('PO-2024-1007', 'TravelDesk Global', 'Sales', 'frank@example.com', '2024-06-19'::date, 12000.00, 'requested')
)
INSERT INTO purchase_orders (po_number, vendor_id, department_id, requested_by, ordered_on, amount, status)
SELECT rows.po_number, v.id, d.id, e.id, rows.ordered_on, rows.amount, rows.status
FROM rows
JOIN vendors v ON v.name = rows.vendor_name
LEFT JOIN departments d ON d.name = rows.department_name
LEFT JOIN employees e ON e.email = rows.requested_by_email
ON CONFLICT (po_number) DO UPDATE
SET vendor_id = EXCLUDED.vendor_id,
    department_id = EXCLUDED.department_id,
    requested_by = EXCLUDED.requested_by,
    ordered_on = EXCLUDED.ordered_on,
    amount = EXCLUDED.amount,
    status = EXCLUDED.status;

WITH rows(asset_tag, assigned_email, office_name, asset_type, model, purchased_on, status) AS (
  VALUES
    ('LAP-0001', 'alice@example.com', 'HCMC Headquarters', 'laptop', 'ThinkPad X1 Carbon', '2023-01-10'::date, 'assigned'),
    ('LAP-0002', 'bao@example.com', 'HCMC Headquarters', 'laptop', 'MacBook Pro 14', '2023-03-08'::date, 'assigned'),
    ('LAP-0003', 'chi@example.com', 'Remote APAC', 'laptop', 'Dell XPS 13', '2023-04-12'::date, 'assigned'),
    ('LAP-0004', 'david@example.com', 'Hanoi Studio', 'laptop', 'MacBook Pro 16', '2022-11-21'::date, 'assigned'),
    ('LAP-0005', 'nhi.phan@example.com', 'HCMC Headquarters', 'laptop', 'ThinkPad P1', '2023-08-03'::date, 'assigned'),
    ('LAP-0006', 'mai.truong@example.com', 'HCMC Headquarters', 'laptop', 'ThinkPad T14', '2024-02-16'::date, 'assigned'),
    ('LAP-0007', 'omar.le@example.com', 'Singapore Office', 'laptop', 'MacBook Air 15', '2024-01-25'::date, 'assigned'),
    ('MON-0001', 'leo.nguyen@example.com', 'Remote APAC', 'monitor', 'Dell U2723QE', '2024-03-11'::date, 'assigned'),
    ('MON-0002', NULL::varchar, 'HCMC Headquarters', 'monitor', 'LG 27UP850', '2024-04-01'::date, 'available'),
    ('PHN-0001', 'sara.tran@example.com', 'Da Nang Hub', 'phone', 'iPhone 15', '2024-02-04'::date, 'assigned'),
    ('SRV-0001', NULL::varchar, 'HCMC Headquarters', 'server', 'Dell PowerEdge R760', '2023-09-01'::date, 'assigned'),
    ('PRF-0001', NULL::varchar, 'Hanoi Studio', 'peripheral', 'Logitech MX Keys', '2024-05-07'::date, 'available')
)
INSERT INTO assets (asset_tag, assigned_to, office_id, asset_type, model, purchased_on, status)
SELECT rows.asset_tag, e.id, o.id, rows.asset_type, rows.model, rows.purchased_on, rows.status
FROM rows
JOIN offices o ON o.name = rows.office_name
LEFT JOIN employees e ON e.email = rows.assigned_email
ON CONFLICT (asset_tag) DO UPDATE
SET assigned_to = EXCLUDED.assigned_to,
    office_id = EXCLUDED.office_id,
    asset_type = EXCLUDED.asset_type,
    model = EXCLUDED.model,
    purchased_on = EXCLUDED.purchased_on,
    status = EXCLUDED.status;

WITH rows(report_number, employee_email, submitted_on, total_amount, status, approver_email) AS (
  VALUES
    ('EXP-2024-001', 'frank@example.com', '2024-06-24'::date, 860.50, 'reimbursed', 'tuan.vo@example.com'),
    ('EXP-2024-002', 'nam.hoang@example.com', '2024-07-02'::date, 420.00, 'approved', 'frank@example.com'),
    ('EXP-2024-003', 'nhi.phan@example.com', '2024-09-18'::date, 310.75, 'reimbursed', 'tuan.vo@example.com'),
    ('EXP-2024-004', 'david@example.com', '2024-10-04'::date, 128.40, 'approved', 'tuan.vo@example.com'),
    ('EXP-2024-005', 'sara.tran@example.com', '2025-01-22'::date, 740.00, 'submitted', 'tuan.vo@example.com'),
    ('EXP-2024-006', 'victor.pham@example.com', '2024-11-28'::date, 260.00, 'rejected', 'hoa@example.com')
)
INSERT INTO expense_reports (report_number, employee_id, submitted_on, total_amount, status, approver_id)
SELECT rows.report_number, e.id, rows.submitted_on, rows.total_amount, rows.status, approver.id
FROM rows
JOIN employees e ON e.email = rows.employee_email
LEFT JOIN employees approver ON approver.email = rows.approver_email
ON CONFLICT (report_number) DO UPDATE
SET employee_id = EXCLUDED.employee_id,
    submitted_on = EXCLUDED.submitted_on,
    total_amount = EXCLUDED.total_amount,
    status = EXCLUDED.status,
    approver_id = EXCLUDED.approver_id;

WITH rows(request_number, employee_email, destination, purpose, departure_date, return_date, estimated_cost, status) AS (
  VALUES
    ('TRV-2024-001', 'frank@example.com', 'Singapore', 'Nimbus Bank quarterly review', '2024-06-12'::date, '2024-06-15'::date, 1450.00, 'completed'),
    ('TRV-2024-002', 'nhi.phan@example.com', 'Singapore', 'Data platform workshop', '2024-09-24'::date, '2024-09-27'::date, 1320.00, 'completed'),
    ('TRV-2024-003', 'sara.tran@example.com', 'Kuala Lumpur', 'Pacific Health onboarding', '2025-01-28'::date, '2025-01-31'::date, 980.00, 'approved'),
    ('TRV-2024-004', 'omar.le@example.com', 'Tokyo', 'Sakura Travel product discovery', '2025-02-10'::date, '2025-02-14'::date, 2100.00, 'requested'),
    ('TRV-2024-005', 'victor.pham@example.com', 'Da Nang', 'Operations site audit', '2024-11-11'::date, '2024-11-12'::date, 220.00, 'completed')
)
INSERT INTO travel_requests (request_number, employee_id, destination, purpose, departure_date, return_date, estimated_cost, status)
SELECT rows.request_number, e.id, rows.destination, rows.purpose, rows.departure_date, rows.return_date, rows.estimated_cost, rows.status
FROM rows
JOIN employees e ON e.email = rows.employee_email
ON CONFLICT (request_number) DO UPDATE
SET employee_id = EXCLUDED.employee_id,
    destination = EXCLUDED.destination,
    purpose = EXCLUDED.purpose,
    departure_date = EXCLUDED.departure_date,
    return_date = EXCLUDED.return_date,
    estimated_cost = EXCLUDED.estimated_cost,
    status = EXCLUDED.status;

WITH rows(request_number, employee_email, leave_type, start_date, end_date, status, approver_email) AS (
  VALUES
    ('LEV-2024-001', 'bao@example.com', 'annual', '2024-12-23'::date, '2024-12-27'::date, 'approved', 'alice@example.com'),
    ('LEV-2024-002', 'emily@example.com', 'sick', '2024-09-05'::date, '2024-09-06'::date, 'approved', 'david@example.com'),
    ('LEV-2024-003', 'mai.truong@example.com', 'annual', '2024-10-14'::date, '2024-10-18'::date, 'approved', 'nhi.phan@example.com'),
    ('LEV-2024-004', 'rita.le@example.com', 'unpaid', '2025-02-03'::date, '2025-02-05'::date, 'requested', 'sara.tran@example.com'),
    ('LEV-2024-005', 'linh.dang@example.com', 'annual', '2024-12-30'::date, '2025-01-03'::date, 'approved', 'tuan.vo@example.com')
)
INSERT INTO leave_requests (request_number, employee_id, leave_type, start_date, end_date, status, approver_id)
SELECT rows.request_number, e.id, rows.leave_type, rows.start_date, rows.end_date, rows.status, approver.id
FROM rows
JOIN employees e ON e.email = rows.employee_email
LEFT JOIN employees approver ON approver.email = rows.approver_email
ON CONFLICT (request_number) DO UPDATE
SET employee_id = EXCLUDED.employee_id,
    leave_type = EXCLUDED.leave_type,
    start_date = EXCLUDED.start_date,
    end_date = EXCLUDED.end_date,
    status = EXCLUDED.status,
    approver_id = EXCLUDED.approver_id;

WITH rows(employee_email, reviewer_email, period, rating, submitted_on, summary) AS (
  VALUES
    ('bao@example.com', 'alice@example.com', '2024-H1', 4.20, '2024-07-05'::date, 'Strong delivery on payments backend.'),
    ('chi@example.com', 'alice@example.com', '2024-H1', 3.80, '2024-07-05'::date, 'Improved debugging and stakeholder updates.'),
    ('mai.truong@example.com', 'nhi.phan@example.com', '2024-H2', 4.50, '2025-01-08'::date, 'Raised analytics engineering standards.'),
    ('hieu.dang@example.com', 'nhi.phan@example.com', '2024-H2', 4.30, '2025-01-08'::date, 'Excellent modeling velocity.'),
    ('ivy.tran@example.com', 'omar.le@example.com', '2024-H2', 4.10, '2025-01-10'::date, 'Strong product discovery with clients.'),
    ('rita.le@example.com', 'sara.tran@example.com', '2024-H2', 4.00, '2025-01-09'::date, 'High customer empathy and follow-through.'),
    ('victor.pham@example.com', 'hoa@example.com', '2024-H2', 3.90, '2025-01-11'::date, 'Reliable operations ownership.'),
    ('grace.nguyen@example.com', 'quang.nguyen@example.com', '2024-H2', 4.00, '2025-01-12'::date, 'Improved campaign reporting quality.')
)
INSERT INTO performance_reviews (employee_id, reviewer_id, period, rating, submitted_on, summary)
SELECT e.id, reviewer.id, rows.period, rows.rating, rows.submitted_on, rows.summary
FROM rows
JOIN employees e ON e.email = rows.employee_email
LEFT JOIN employees reviewer ON reviewer.email = rows.reviewer_email
ON CONFLICT (employee_id, period) DO UPDATE
SET reviewer_id = EXCLUDED.reviewer_id,
    rating = EXCLUDED.rating,
    submitted_on = EXCLUDED.submitted_on,
    summary = EXCLUDED.summary;

WITH rows(employee_email, event_type, effective_on, amount_delta, reason) AS (
  VALUES
    ('bao@example.com', 'raise', '2024-07-01'::date, 250.00, 'Promotion calibration'),
    ('mai.truong@example.com', 'raise', '2025-01-01'::date, 300.00, 'Senior analytics scope'),
    ('hieu.dang@example.com', 'bonus', '2025-01-15'::date, 1200.00, 'Data platform milestone'),
    ('rita.le@example.com', 'bonus', '2025-01-15'::date, 900.00, 'Customer retention result'),
    ('victor.pham@example.com', 'adjustment', '2024-11-01'::date, 180.00, 'Market adjustment'),
    ('grace.nguyen@example.com', 'bonus', '2024-12-20'::date, 650.00, 'Campaign attribution launch')
)
INSERT INTO compensation_events (employee_id, event_type, effective_on, amount_delta, reason)
SELECT e.id, rows.event_type, rows.effective_on, rows.amount_delta, rows.reason
FROM rows
JOIN employees e ON e.email = rows.employee_email
ON CONFLICT (employee_id, event_type, effective_on) DO UPDATE
SET amount_delta = EXCLUDED.amount_delta,
    reason = EXCLUDED.reason;

WITH rows(code, title, provider, category, duration_hours) AS (
  VALUES
    ('TRN-SQL-101', 'Advanced SQL for Analytics', 'DataCraft', 'Data', 12.00),
    ('TRN-SEC-201', 'Secure Coding Review', 'SecureGate Academy', 'Security', 8.00),
    ('TRN-PM-110', 'Practical Project Management', 'OpsGuild', 'Operations', 10.00),
    ('TRN-UX-120', 'Research Interviews in Practice', 'DesignKit Pro', 'Design', 6.00),
    ('TRN-SALES-130', 'Enterprise Discovery Calls', 'RevenueLab', 'Sales', 5.50),
    ('TRN-CS-140', 'Handling Escalations', 'SuccessLab', 'Support', 4.00),
    ('TRN-FIN-150', 'Forecasting and Budget Control', 'LedgerWorks', 'Finance', 7.50)
)
INSERT INTO training_courses (code, title, provider, category, duration_hours)
SELECT code, title, provider, category, duration_hours
FROM rows
ON CONFLICT (code) DO UPDATE
SET title = EXCLUDED.title,
    provider = EXCLUDED.provider,
    category = EXCLUDED.category,
    duration_hours = EXCLUDED.duration_hours;

WITH rows(employee_email, course_code, enrolled_on, completed_on, score, status) AS (
  VALUES
    ('mai.truong@example.com', 'TRN-SQL-101', '2024-09-02'::date, '2024-09-14'::date, 92.50, 'completed'),
    ('hieu.dang@example.com', 'TRN-SQL-101', '2024-09-02'::date, '2024-09-14'::date, 95.00, 'completed'),
    ('bao@example.com', 'TRN-SEC-201', '2024-11-01'::date, '2024-11-09'::date, 88.00, 'completed'),
    ('minh.pham@example.com', 'TRN-SEC-201', '2024-11-01'::date, '2024-11-09'::date, 93.00, 'completed'),
    ('victor.pham@example.com', 'TRN-PM-110', '2024-10-01'::date, '2024-10-12'::date, 84.00, 'completed'),
    ('david@example.com', 'TRN-UX-120', '2024-08-05'::date, '2024-08-10'::date, 91.00, 'completed'),
    ('frank@example.com', 'TRN-SALES-130', '2024-06-01'::date, '2024-06-06'::date, 89.50, 'completed'),
    ('rita.le@example.com', 'TRN-CS-140', '2025-01-05'::date, NULL::date, NULL::numeric, 'enrolled'),
    ('tuan.vo@example.com', 'TRN-FIN-150', '2024-12-02'::date, '2024-12-10'::date, 90.00, 'completed')
)
INSERT INTO course_enrollments (employee_id, course_id, enrolled_on, completed_on, score, status)
SELECT e.id, tc.id, rows.enrolled_on, rows.completed_on, rows.score, rows.status
FROM rows
JOIN employees e ON e.email = rows.employee_email
JOIN training_courses tc ON tc.code = rows.course_code
ON CONFLICT (employee_id, course_id) DO UPDATE
SET enrolled_on = EXCLUDED.enrolled_on,
    completed_on = EXCLUDED.completed_on,
    score = EXCLUDED.score,
    status = EXCLUDED.status;

WITH rows(ticket_number, client_name, project_name, contact_email, owner_email, priority, status, opened_at, closed_at) AS (
  VALUES
    ('TCK-2024-0001', 'Nimbus Bank', 'Payments API v2', 'clara.wong@nimbusbank.test', 'bao@example.com', 'high', 'resolved', '2024-04-10 09:10:00'::timestamp, '2024-04-11 15:30:00'::timestamp),
    ('TCK-2024-0002', 'Acme Retail', 'Mobile Redesign', 'hannah.lee@acmeretail.test', 'emily@example.com', 'medium', 'closed', '2024-05-14 11:00:00'::timestamp, '2024-05-17 10:20:00'::timestamp),
    ('TCK-2024-0003', 'Lotus Logistics', 'Support SLA Tracker', 'mai.pham@lotuslogistics.test', 'rita.le@example.com', 'urgent', 'pending', '2024-12-09 08:45:00'::timestamp, NULL::timestamp),
    ('TCK-2024-0004', 'Pacific Health', 'Customer Health Score', 'aisha.rahman@pacifichealth.test', 'sara.tran@example.com', 'high', 'open', '2025-01-24 13:15:00'::timestamp, NULL::timestamp),
    ('TCK-2024-0005', 'Aurora Telecom', 'Product Usage Telemetry', 'miguel.santos@auroratelecom.test', 'leo.nguyen@example.com', 'medium', 'resolved', '2024-10-18 10:30:00'::timestamp, '2024-10-20 16:10:00'::timestamp),
    ('TCK-2024-0006', 'GreenGrid Energy', 'Cloud Cost Optimization', 'somchai.prasert@greengrid.test', 'victor.pham@example.com', 'low', 'open', '2024-11-25 14:40:00'::timestamp, NULL::timestamp)
)
INSERT INTO support_tickets (ticket_number, client_id, project_id, opened_by_contact_id, owner_id, priority, status, opened_at, closed_at)
SELECT rows.ticket_number, c.id, p.id, cc.id, e.id, rows.priority, rows.status, rows.opened_at, rows.closed_at
FROM rows
LEFT JOIN clients c ON c.name = rows.client_name
LEFT JOIN projects p ON p.name = rows.project_name
LEFT JOIN client_contacts cc ON cc.email = rows.contact_email
LEFT JOIN employees e ON e.email = rows.owner_email
ON CONFLICT (ticket_number) DO UPDATE
SET client_id = EXCLUDED.client_id,
    project_id = EXCLUDED.project_id,
    opened_by_contact_id = EXCLUDED.opened_by_contact_id,
    owner_id = EXCLUDED.owner_id,
    priority = EXCLUDED.priority,
    status = EXCLUDED.status,
    opened_at = EXCLUDED.opened_at,
    closed_at = EXCLUDED.closed_at;

WITH rows(ticket_number, author_email, body, created_at) AS (
  VALUES
    ('TCK-2024-0001', 'bao@example.com', 'Confirmed duplicate callback from provider sandbox.', '2024-04-10 09:30:00'::timestamp),
    ('TCK-2024-0001', 'alice@example.com', 'Patch approved for production hotfix window.', '2024-04-10 14:15:00'::timestamp),
    ('TCK-2024-0002', 'emily@example.com', 'Updated mobile color token and attached QA screenshots.', '2024-05-15 16:00:00'::timestamp),
    ('TCK-2024-0003', 'rita.le@example.com', 'Waiting on client export of historical SLA buckets.', '2024-12-09 10:05:00'::timestamp),
    ('TCK-2024-0004', 'sara.tran@example.com', 'Opened follow-up with data team about churn labels.', '2025-01-24 14:00:00'::timestamp),
    ('TCK-2024-0005', 'leo.nguyen@example.com', 'Telemetry event dropped because SDK version was pinned.', '2024-10-18 11:15:00'::timestamp),
    ('TCK-2024-0006', 'victor.pham@example.com', 'Cost anomaly linked to idle staging cluster.', '2024-11-25 15:20:00'::timestamp)
)
INSERT INTO ticket_comments (ticket_id, author_employee_id, body, created_at)
SELECT st.id, e.id, rows.body, rows.created_at
FROM rows
JOIN support_tickets st ON st.ticket_number = rows.ticket_number
LEFT JOIN employees e ON e.email = rows.author_email
ON CONFLICT (ticket_id, author_employee_id, created_at) DO UPDATE
SET body = EXCLUDED.body;

WITH rows(department_name, owner_email, quarter, objective, status) AS (
  VALUES
    ('Engineering', 'alice@example.com', '2024-Q4', 'Improve payment platform reliability', 'active'),
    ('Data', 'nhi.phan@example.com', '2024-Q4', 'Establish trusted executive metrics', 'active'),
    ('Product', 'omar.le@example.com', '2025-Q1', 'Increase adoption of core workflows', 'draft'),
    ('Sales', 'frank@example.com', '2024-Q4', 'Grow strategic APAC pipeline', 'active'),
    ('Customer Success', 'sara.tran@example.com', '2025-Q1', 'Reduce enterprise escalation time', 'at_risk'),
    ('Finance', 'tuan.vo@example.com', '2024-Q4', 'Shorten monthly close cycle', 'completed')
)
INSERT INTO okrs (department_id, owner_id, quarter, objective, status)
SELECT d.id, e.id, rows.quarter, rows.objective, rows.status
FROM rows
JOIN departments d ON d.name = rows.department_name
LEFT JOIN employees e ON e.email = rows.owner_email
ON CONFLICT (department_id, quarter, objective) DO UPDATE
SET owner_id = EXCLUDED.owner_id,
    status = EXCLUDED.status;

WITH rows(department_name, quarter, objective, metric_name, target_value, current_value, unit) AS (
  VALUES
    ('Engineering', '2024-Q4', 'Improve payment platform reliability', 'Critical incidents', 0, 1, 'count'),
    ('Engineering', '2024-Q4', 'Improve payment platform reliability', 'Webhook success rate', 99.90, 99.72, 'percent'),
    ('Data', '2024-Q4', 'Establish trusted executive metrics', 'Certified KPI definitions', 35, 27, 'count'),
    ('Data', '2024-Q4', 'Establish trusted executive metrics', 'Dashboard freshness SLA', 98, 96, 'percent'),
    ('Product', '2025-Q1', 'Increase adoption of core workflows', 'Weekly active accounts', 420, 310, 'accounts'),
    ('Product', '2025-Q1', 'Increase adoption of core workflows', 'Feature adoption rate', 38, 24, 'percent'),
    ('Sales', '2024-Q4', 'Grow strategic APAC pipeline', 'Qualified pipeline', 900000, 720000, 'USD'),
    ('Customer Success', '2025-Q1', 'Reduce enterprise escalation time', 'Median first response', 2, 3.5, 'hours'),
    ('Finance', '2024-Q4', 'Shorten monthly close cycle', 'Close duration', 5, 4, 'days')
)
INSERT INTO key_results (okr_id, metric_name, target_value, current_value, unit)
SELECT o.id, rows.metric_name, rows.target_value, rows.current_value, rows.unit
FROM rows
JOIN departments d ON d.name = rows.department_name
JOIN okrs o ON o.department_id = d.id AND o.quarter = rows.quarter AND o.objective = rows.objective
ON CONFLICT (okr_id, metric_name) DO UPDATE
SET target_value = EXCLUDED.target_value,
    current_value = EXCLUDED.current_value,
    unit = EXCLUDED.unit;

WITH rows(event_key, actor_email, entity_type, entity_name, action, occurred_at, metadata) AS (
  VALUES
    ('AUD-2024-0001', 'alice@example.com', 'project', 'Payments API v2', 'status_changed', '2024-04-01 10:15:00'::timestamp, '{"from":"planning","to":"active"}'::jsonb),
    ('AUD-2024-0002', 'nhi.phan@example.com', 'project', 'Data Warehouse Modernization', 'milestone_completed', '2024-09-27 17:05:00'::timestamp, '{"milestone":"Source inventory"}'::jsonb),
    ('AUD-2024-0003', 'tuan.vo@example.com', 'invoice', 'INV-2024-0004', 'marked_overdue', '2024-07-11 09:00:00'::timestamp, '{"days_past_due":1}'::jsonb),
    ('AUD-2024-0004', 'sara.tran@example.com', 'ticket', 'TCK-2024-0004', 'ticket_opened', '2025-01-24 13:15:00'::timestamp, '{"priority":"high"}'::jsonb),
    ('AUD-2024-0005', 'victor.pham@example.com', 'asset', 'SRV-0001', 'asset_verified', '2024-11-18 12:00:00'::timestamp, '{"location":"HCMC Headquarters"}'::jsonb),
    ('AUD-2024-0006', 'linh.dang@example.com', 'employee', 'bao@example.com', 'profile_updated', '2024-07-01 08:30:00'::timestamp, '{"field":"job_level"}'::jsonb)
)
INSERT INTO audit_events (event_key, actor_id, entity_type, entity_id, action, occurred_at, metadata)
SELECT rows.event_key,
       actor.id,
       rows.entity_type,
       CASE rows.entity_type
         WHEN 'project' THEN p.id
         WHEN 'invoice' THEN i.id
         WHEN 'ticket' THEN st.id
         WHEN 'asset' THEN a.id
         WHEN 'employee' THEN entity_employee.id
         ELSE NULL
       END AS entity_id,
       rows.action,
       rows.occurred_at,
       rows.metadata
FROM rows
LEFT JOIN employees actor ON actor.email = rows.actor_email
LEFT JOIN projects p ON rows.entity_type = 'project' AND p.name = rows.entity_name
LEFT JOIN invoices i ON rows.entity_type = 'invoice' AND i.invoice_number = rows.entity_name
LEFT JOIN support_tickets st ON rows.entity_type = 'ticket' AND st.ticket_number = rows.entity_name
LEFT JOIN assets a ON rows.entity_type = 'asset' AND a.asset_tag = rows.entity_name
LEFT JOIN employees entity_employee ON rows.entity_type = 'employee' AND entity_employee.email = rows.entity_name
ON CONFLICT (event_key) DO UPDATE
SET actor_id = EXCLUDED.actor_id,
    entity_type = EXCLUDED.entity_type,
    entity_id = EXCLUDED.entity_id,
    action = EXCLUDED.action,
    occurred_at = EXCLUDED.occurred_at,
    metadata = EXCLUDED.metadata;

ANALYZE;

COMMIT;
