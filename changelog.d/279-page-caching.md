- An HTML page without a `Cache-Control` of its own goes out with `private, no-cache`, so no shared cache
  gives the page of one visitor to another. A page that is the same for everybody needs a header of
  its own to be cached. An answer that brings a visitor its cookie is private in any case (#279).
