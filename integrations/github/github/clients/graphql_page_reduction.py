
MIN_GRAPHQL_PAGE_SIZE = 1
GRAPHQL_REDUCTION_SIZE = 5


def reduce_graphql_page_size(current_page_size: int) -> int | None:
    """The next smaller GraphQL `first`, or None when already at the floor."""
    if current_page_size <= MIN_GRAPHQL_PAGE_SIZE:
        return None
    return max(current_page_size - GRAPHQL_REDUCTION_SIZE, MIN_GRAPHQL_PAGE_SIZE)
