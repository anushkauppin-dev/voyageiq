import { Link } from 'react-router-dom';
import { Compass } from 'lucide-react';
import { Button, Card, EmptyState } from '../components/ui/primitives';

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-xl px-4 py-16">
      <Card>
        <EmptyState
          icon={Compass}
          title="Off the chart"
          action={
            <Link to="/dashboard">
              <Button variant="primary">Back to dashboard</Button>
            </Link>
          }
        >
          This page does not exist.
        </EmptyState>
      </Card>
    </div>
  );
}
