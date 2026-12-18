import { FileQuestion } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState } from "../components/ui";

export function NotFoundPage() {
  return (
    <EmptyState icon={FileQuestion} title="הדף לא נמצא">
      <Link to="/" className="text-series-1 underline">חזרה ללוח הבקרה</Link>
    </EmptyState>
  );
}
