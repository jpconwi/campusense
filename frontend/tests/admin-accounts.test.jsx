// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";
import AdminAccounts from "../src/pages/AdminAccounts.jsx";
import { api } from "../src/api.js";

vi.mock("../src/api.js", () => ({
  api: vi.fn(),
  apiUrl: (path) => path,
}));
vi.mock("../src/auth.jsx", () => ({
  useAuth: () => ({ user: { role: "admin" }, setFlash: vi.fn() }),
}));

const account = {
  id: 42,
  name: "Jazzlee Esteban",
  email: "jazzlee@nemsu.edu.ph",
  role: "student",
  registration_type: "student",
  approval_status: "Pending",
  review_status: "Unreviewed",
  face_review_status: "Pending",
  created_at: "2026-12-11 17:00:00 PM",
  is_nemsu: false,
  has_verification_document: true,
  has_id_back_document: true,
  has_face_image: true,
  verification_document_kind: "id",
  approval_missing: [],
};

describe("account review confirmations", () => {
  let data;

  beforeEach(() => {
    data = {
      rows: [{ ...account }],
      counts: { pending: 1, checked: 0, flagged: 0, rejected: 0 },
    };
    api.mockImplementation((path, options = {}) => {
      if (path === "/api/admin/accounts") return Promise.resolve(data);
      if (path.endsWith("/face-review")) {
        data = { ...data, rows: data.rows.map((row) => ({ ...row, face_review_status: "Verified" })) };
        return Promise.resolve({ message: "Selfie marked verified.", face_review_status: "Verified" });
      }
      if (path.endsWith("/check")) {
        data = { ...data, rows: data.rows.map((row) => ({ ...row, review_status: "Checked" })) };
        return Promise.resolve({ message: "Account checked.", review_status: "Checked" });
      }
      if (path.endsWith("/approve")) {
        data = { ...data, rows: data.rows.map((row) => ({ ...row, review_status: "Checked" })) };
        return Promise.resolve({ message: "Review completed.", approval_status: "Approved", review_status: "Checked" });
      }
      return Promise.reject(new Error(`Unexpected API call: ${path}`));
    });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("confirms each one-time action and disables it after success", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><AdminAccounts /></MemoryRouter>);

    const accountButtons = await screen.findAllByRole("button", { name: /Jazzlee Esteban/ });
    await user.click(accountButtons[0]);
    await user.click(screen.getByRole("button", { name: "Mark Verified" }));

    let dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByText("Confirm selfie verification")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Mark Verified" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Mark Verified" })).toBeDisabled());

    await user.click(screen.getByRole("button", { name: "Mark checked" }));
    dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByText("Confirm account check")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Mark checked" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Mark checked" })).toBeDisabled());
  });

  it("shows a confirmation before completing an already-active account review", async () => {
    data = {
      rows: [{
        ...account,
        is_nemsu: true,
        approval_status: "Approved",
        face_review_status: "Verified",
      }],
      counts: { pending: 1, checked: 0, flagged: 0, rejected: 0 },
    };
    const user = userEvent.setup();
    render(<MemoryRouter><AdminAccounts /></MemoryRouter>);

    const accountButtons = await screen.findAllByRole("button", { name: /Jazzlee Esteban/ });
    await user.click(accountButtons[0]);
    await user.click(screen.getByRole("button", { name: "Complete review" }));

    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByText("Confirm account approval")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Complete review" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/admin/accounts/42/approve", {
      method: "POST", json: {},
    }));
  });
});
