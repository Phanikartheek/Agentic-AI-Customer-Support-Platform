import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("SupportIQ Frontend", () => {
  it("renders login form and validates short password", () => {
    renderAt("/login");
    expect(screen.getByText(/Sign in to ShopEase Support/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Email/i), {
      target: { value: "maya@shopease.synthetic" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: "123" } });
    fireEvent.submit(screen.getByRole("button", { name: /Sign in/i }).closest("form")!);
    expect(
      screen.getByText(/Enter a valid email and a password of at least 8 characters/i),
    ).toBeInTheDocument();
  });

  it("redirects unauthenticated protected routes to /login", () => {
    localStorage.clear();
    renderAt("/customer");
    expect(screen.getByText(/Sign in to ShopEase Support/i)).toBeInTheDocument();
  });

  it("renders registration page", () => {
    renderAt("/register");
    expect(screen.getByText(/Create customer account/i)).toBeInTheDocument();
  });
});
