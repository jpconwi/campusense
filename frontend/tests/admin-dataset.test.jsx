// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";
import AdminDataset from "../src/pages/AdminDataset.jsx";
import { api } from "../src/api.js";

vi.mock("../src/api.js", () => ({ api: vi.fn() }));
vi.mock("../src/auth.jsx", () => ({ useAuth: () => ({ setFlash: vi.fn() }) }));

const roomData = {
  title: "Rooms",
  rows: [],
  fields: [
    ["room_id", "Room ID", true],
    ["name", "Name", true],
    ["equipment", "Equipment", false, "multiselect", ["Chairs", "Student Desks", "Projector", "None", "Other"]],
  ],
};

describe("room equipment selector", () => {
  beforeEach(() => {
    api.mockImplementation((path, options = {}) => options.method === "POST"
      ? Promise.resolve({ message: "Room added." })
      : Promise.resolve(roomData));
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("allows multiple equipment selections and saves them as a list", async () => {
    const user = userEvent.setup();
    render(<AdminDataset kind="rooms" tabs={[]} onSelectTab={vi.fn()} />);

    await user.click(await screen.findByRole("button", { name: "Add room" }));
    await user.type(screen.getByRole("textbox"), "Room 204");
    await user.click(screen.getByRole("button", { name: "Select equipment" }));
    await user.click(screen.getByRole("checkbox", { name: "Chairs" }));
    await user.click(screen.getByRole("checkbox", { name: "Student Desks" }));
    await user.click(screen.getByRole("button", { name: "Add", exact: true }));

    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/admin/rooms", {
      method: "POST",
      json: expect.objectContaining({ name: "Room 204", equipment: "Chairs, Student Desks" }),
    }));
  });
});
