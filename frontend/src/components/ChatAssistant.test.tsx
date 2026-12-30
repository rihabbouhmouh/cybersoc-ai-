import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link } from "react-router-dom";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { ChatAssistant } from "./ChatAssistant";

async function ask(question: string) {
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "SOC Assistant" }));
  await user.type(screen.getByLabelText("Ask a question"), question);
  await user.click(screen.getByRole("button", { name: "Send" }));
  return user;
}

describe("ChatAssistant", () => {
  it("is hidden for unauthenticated users and viewers", () => {
    const first = renderWithProviders(<ChatAssistant />, "/", { session: null });
    expect(screen.queryByRole("button", { name: "SOC Assistant" })).toBeNull();
    first.unmount();
    renderWithProviders(<ChatAssistant />, "/", { session: { userId: "viewer-01", token: "test", role: "viewer" } });
    expect(screen.queryByRole("button", { name: "SOC Assistant" })).toBeNull();
  });

  it("sends incident ID with bearer auth and renders untrusted answers as text", async () => {
    const answer = '<img src=x onerror="alert(1)">';
    const { calls } = mockApi([{ method: "POST", path: /\/api\/v1\/chat$/,
      reply: req => {
        expect(req.headers.get("authorization")).toBe("Bearer test-token");
        return json({ answer, model_id: "qwen-soc-v1", incident_id: "inc-1" });
      } }]);
    renderWithProviders(<ChatAssistant />, "/incidents/inc-1");
    await ask("Explain evidence");
    expect(await screen.findByText(answer)).toBeInTheDocument();
    expect(document.querySelector(".chat-answer img")).toBeNull();
    expect(calls[0].body).toEqual({ question: "Explain evidence", incident_id: "inc-1" });
  });

  it("supports general questions and reports model errors without losing the draft", async () => {
    const { calls } = mockApi([{ method: "POST", path: /\/api\/v1\/chat$/,
      reply: () => apiError(503, "INTERNAL_ERROR", "Assistant unavailable", true) }]);
    renderWithProviders(<ChatAssistant />);
    await ask("What is a SOC?");
    expect(await screen.findByText("Assistant unavailable")).toBeInTheDocument();
    expect(screen.getByLabelText("Ask a question")).toHaveValue("What is a SOC?");
    expect(calls[0].body).toEqual({ question: "What is a SOC?", incident_id: null });
  });

  it("clears the conversation when moving to another incident", async () => {
    mockApi([{ method: "POST", path: /\/api\/v1\/chat$/, reply: () => json({ answer: "First incident details" }) }]);
    renderWithProviders(<><Link to="/incidents/inc-2">Other incident</Link><ChatAssistant /></>, "/incidents/inc-1");
    const user = await ask("Explain");
    expect(await screen.findByText("First incident details")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Other incident" }));
    expect(screen.queryByText("First incident details")).toBeNull();
    await user.click(screen.getByRole("button", { name: "SOC Assistant" }));
    expect(screen.getByText("Context: inc-2")).toBeInTheDocument();
    expect(screen.queryByText("First incident details")).toBeNull();
  });
});
