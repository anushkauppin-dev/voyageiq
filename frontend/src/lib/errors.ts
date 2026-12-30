import type { ApiError } from '../services/api';

export function errorTitle(e: ApiError): string {
  switch (e.kind) {
    case 'network':
      return 'Backend unreachable';
    case 'timeout':
      return 'Request timed out';
    case 'validation':
      return 'Invalid input';
    case 'route':
      return 'No route could be computed';
    case 'server':
      return 'Backend error';
    case 'aborted':
      return 'Request cancelled';
    default:
      return 'Request failed';
  }
}
