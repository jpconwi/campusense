// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";
import AdminList from "../src/pages/AdminList.jsx";
import { api } from "../src/api.js";

vi.mock("../src/api.js", () => ({
  api: vi.fn(),
  apiUrl: (path) => path,
  slug: (value) => String(value || "").toLowerCase().replace(/\s+/g, "-"),
}));
vi.mock("../src/auth.jsx", () => ({
  useAuth: () => ({ user: { role: "admin" }, setFlash: vi.fn() }),
}));

const reportData = {
  spec: { title: "Campus Reports", pdf: true },
  rows: [{
    id: 2,
    record_kind: "problem",
    report_type: "Problem",
    description: "Road in front of the admin building",
    location: "Admin building",
    status: "Pending",
    priority: "Medium",
    created_at: "2026-12-11 14:00:00",
    reporter_name: "Julie Anne",
    reporter_email: "julie@nemsu.edu.ph",
    assigned_admin_email: "admin@nemsu.edu.ph",
  }],
  columns: [],
  statuses: ["Pending", "In Progress", "Resolved"],
  pagination: { pages: 1, total: 1 },
  current: "",
  assignees: [],
};

describe("regular admin report actions", () => {
  beforeEach(() => api.mockResolvedValue(reportData));
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("does not show a delete report button", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><AdminList kind="reports" /></MemoryRouter>);

    await user.click(await screen.findByRole("button", { name: "Open details for NEMSAI-0002" }));
    expect(screen.queryByRole("button", { name: "Delete report" })).not.toBeInTheDocument();
  });
});
