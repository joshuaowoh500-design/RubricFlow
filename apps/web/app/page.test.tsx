import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import HomePage from "./page";

describe("HomePage", () => {
  it("displays the product name", () => {
    render(<HomePage />);
    expect(screen.getByRole("heading", { name: "RubricFlow Enterprise" })).toBeInTheDocument();
  });
});
